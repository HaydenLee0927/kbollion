"""Pick a day's 7 prompts from the store, assign rarity tiers, and export the card.

    python3 -m kbollion_data.make_card 2026-12-15 --db kbo.sqlite
    python3 -m kbollion_data.make_card 2026-12-15 2026-12-21 --db kbo.sqlite   # a week

Tiers come from each answer's familiarity rank *within the prompt*: the best-known quarter of the
answers are singles, the most obscure tenth are grand slams. Namesakes (same Hangul name) are merged
into one answer, since a player can't tell them apart by typing; the merged answer takes the more
familiar tier. The plain card (answers readable) goes to cards/ for review; the encoded one to
web/public/cards/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sqlite3
from pathlib import Path

from .export import write_card
from .prompts import generate
from .romanize import romanizations

ROOT = Path(__file__).resolve().parents[1]
WEB_CARDS = ROOT.parent / "web" / "public" / "cards"
PLAIN_CARDS = ROOT / "cards"
PROMPTS_PER_CARD = 7
# Cumulative share of answers (most familiar first) at which each tier ends.
TIER_CUTS = ((0.25, 1), (0.50, 2), (0.75, 3), (0.90, 4), (1.01, 5))
NO_REPEAT_DAYS = 60
# Prompt kinds whose answer lists are complete: official award/title lists, or computed from full
# season stat lines. Other kinds (Wikidata club stints, schools, birthplaces, positions) can miss
# valid answers, so a card uses at most MAX_PARTIAL of them.
COMPLETE_KINDS = ("award", "golden-glove", "titles", "season-", "career-", "regular")
MAX_PARTIAL = 3


def is_complete(prompt: dict) -> bool:
    if "complete" in prompt:  # stat prompts know whether their seasons have full rosters
        return prompt["complete"]
    return prompt["kind"].startswith(COMPLETE_KINDS)


def tier_for(rank: int, n: int) -> int:
    pos = rank / max(n - 1, 1) if n > 1 else 0.0
    for cut, tier in TIER_CUTS:
        if pos < cut:
            return tier
    return 5


def answers_for(con: sqlite3.Connection, player_ids: list[str]) -> list[dict]:
    q = f"""SELECT p.id, p.name_ko, p.name_en, COALESCE(f.score, 0) FROM player p
            LEFT JOIN familiarity f ON f.player_id = p.id WHERE p.id IN ({','.join('?' * len(player_ids))})"""
    rows = sorted(con.execute(q, player_ids), key=lambda r: (-r[3], r[1]))
    merged: dict[str, dict] = {}
    for rank, (pid, ko, en, _) in enumerate(rows):
        tier = tier_for(rank, len(rows))
        if ko in merged:  # namesake: keep the first (more familiar) tier
            merged[ko]["id"] += "+" + pid
            if en and en not in merged[ko]["names"]:
                merged[ko]["names"].append(en)
            continue
        roman = romanizations(ko)
        names = list(dict.fromkeys([ko, *([en] if en else []), *roman]))
        merged[ko] = {"id": pid, "display": {"ko": ko, "en": en or (roman[0] if roman else ko)},
                      "names": names, "tier": tier}
    return list(merged.values())


def recent_prompt_ids(cards_dir: Path, day: dt.date) -> set[str]:
    used = set()
    for path in cards_dir.glob("????-??-??.json"):
        try:
            d = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if d < day and (day - d).days <= NO_REPEAT_DAYS:  # earlier cards only, so re-runs are stable
            used |= {p["id"] for p in json.loads(path.read_text(encoding="utf-8"))["prompts"]}
    return used


def pick(candidates: list[dict], day: dt.date, avoid: set[str]) -> list[dict]:
    """Deterministic per date; one prompt per kind before any kind repeats; at most MAX_PARTIAL
    prompts with possibly incomplete answer lists (unless there aren't enough complete ones)."""
    rng = random.Random(f"kbollion-{day.isoformat()}")
    pool = [c for c in candidates if c["id"] not in avoid] or list(candidates)
    rng.shuffle(pool)
    chosen: list[dict] = []
    for distinct_kinds in (True, False):
        for c in pool:
            if len(chosen) == PROMPTS_PER_CARD:
                break
            if c in chosen or (distinct_kinds and c["kind"] in {x["kind"] for x in chosen}):
                continue
            if not is_complete(c) and sum(not is_complete(x) for x in chosen) >= MAX_PARTIAL:
                continue
            chosen.append(c)
    for c in pool:  # not enough complete prompts: fill up regardless
        if len(chosen) == PROMPTS_PER_CARD:
            break
        if c not in chosen:
            chosen.append(c)
    return chosen


def make_card(con: sqlite3.Connection, day: dt.date, web_cards: Path = WEB_CARDS,
              plain_cards: Path = PLAIN_CARDS) -> dict:
    candidates = generate(con)
    if len(candidates) < PROMPTS_PER_CARD:
        raise SystemExit(f"only {len(candidates)} usable prompts in the store; load more seasons")
    prompts = pick(candidates, day, recent_prompt_ids(web_cards, day))
    card = {"date": day.isoformat(), "prompts": [
        {"id": p["id"], "text": p["text"], "answers": answers_for(con, p["player_ids"])} for p in prompts]}
    plain_cards.mkdir(parents=True, exist_ok=True)
    (plain_cards / f"{card['date']}.json").write_text(
        json.dumps(card, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_card(card, web_cards)
    return card


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("start", type=dt.date.fromisoformat)
    ap.add_argument("end", type=dt.date.fromisoformat, nargs="?")
    ap.add_argument("--db", type=Path, default=ROOT / "kbo.sqlite")
    ap.add_argument("--out", type=Path, default=WEB_CARDS)
    args = ap.parse_args(argv)
    con = sqlite3.connect(args.db)
    day = args.start
    while day <= (args.end or args.start):
        card = make_card(con, day, args.out)
        print(day, [f"{p['id']} ({len(p['answers'])})" for p in card["prompts"]])
        day += dt.timedelta(days=1)


if __name__ == "__main__":
    main()
