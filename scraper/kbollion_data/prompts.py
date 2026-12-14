"""Turn the SQLite store into candidate trivia prompts, each with the full set of valid answers.

A prompt is {"id", "kind", "text": {"ko", "en"}, "player_ids": [...]}. Ids are stable across runs
so `make_card` can avoid repeating a prompt. Only prompts with MIN..MAX answers are kept: fewer is
a lookup, more makes rarity meaningless.
"""
from __future__ import annotations

import sqlite3
from itertools import combinations

from .franchises import BY_ID, FRANCHISES, Franchise

MIN_ANSWERS = 8
MAX_ANSWERS = 150
DECADES = (1980, 1990, 2000, 2010, 2020)


def franchise_label(f: Franchise) -> dict:
    """'KIA 타이거즈(해태 포함)' / 'KIA Tigers (incl. Haitai)'."""
    prior = [e for e in f.eras[:-1]]
    if not prior:
        return {"ko": f.current.ko, "en": f.current.en}
    ko = "·".join(dict.fromkeys(e.short_ko for e in prior))
    en = ", ".join(dict.fromkeys(e.short_en for e in prior))
    return {"ko": f"{f.current.ko}({ko} 포함)", "en": f"{f.current.en} (incl. {en})"}


def with_gwa(word: str) -> str:
    """Attach 와/과 by the last Hangul syllable's final consonant (digits/latin read as Korean)."""
    for ch in reversed(word):
        if 0xAC00 <= ord(ch) <= 0xD7A3:
            return word + ("과" if (ord(ch) - 0xAC00) % 28 else "와")
        if ch.isalnum():
            # Letters/digits as read aloud: G(지)->와, L(엘)/M(엠)/N(엔)/R(알)/0(영)/1(일)/3(삼)/6(육)/7(칠)/8(팔)->과
            return word + ("과" if ch.upper() in "LMNR013678" else "와")
    return word + "와(과)"


def decade_label(d: int) -> dict:
    return {"ko": f"{d}년대", "en": f"the {d}s"}


# (id, table, condition SQL, ko phrase, en phrase)
SEASON_FEATS = (
    ("hr40", "batting_season", "hr >= 40", "한 시즌 40홈런 이상을 친", "hit 40+ home runs in a season"),
    ("hr30", "batting_season", "hr >= 30", "한 시즌 30홈런 이상을 친", "hit 30+ home runs in a season"),
    ("hr20", "batting_season", "hr >= 20", "한 시즌 20홈런 이상을 친", "hit 20+ home runs in a season"),
    ("h170", "batting_season", "h >= 170", "한 시즌 170안타 이상을 친", "had 170+ hits in a season"),
    ("h150", "batting_season", "h >= 150", "한 시즌 150안타 이상을 친", "had 150+ hits in a season"),
    ("rbi100", "batting_season", "rbi >= 100", "한 시즌 100타점 이상을 올린", "drove in 100+ runs in a season"),
    ("avg330", "batting_season", "avg >= 0.330 AND pa >= 400", "한 시즌 타율 0.330 이상(400타석 이상)을 기록한",
     "hit .330+ in a season (400+ PA)"),
    ("sb40", "batting_season", "sb >= 40", "한 시즌 40도루 이상을 기록한", "stole 40+ bases in a season"),
    ("w15", "pitching_season", "w >= 15", "한 시즌 15승 이상을 거둔", "won 15+ games in a season"),
    ("w10", "pitching_season", "w >= 10", "한 시즌 10승 이상을 거둔", "won 10+ games in a season"),
    ("sv30", "pitching_season", "sv >= 30", "한 시즌 30세이브 이상을 기록한", "saved 30+ games in a season"),
    ("sv20", "pitching_season", "sv >= 20", "한 시즌 20세이브 이상을 기록한", "saved 20+ games in a season"),
    ("hld20", "pitching_season", "hld >= 20", "한 시즌 20홀드 이상을 기록한", "recorded 20+ holds in a season"),
    ("so150", "pitching_season", "so >= 150", "한 시즌 150탈삼진 이상을 기록한", "struck out 150+ in a season"),
    ("era2", "pitching_season", "era < 2.5 AND outs >= 432", "한 시즌 평균자책점 2.50 미만(144이닝 이상)을 기록한",
     "posted a sub-2.50 ERA in a season (144+ IP)"),
)

CAREER_FEATS = (
    ("chr200", "batting_season", "SUM(hr) >= 200", "통산 200홈런 이상을 친", "hit 200+ career home runs"),
    ("chr100", "batting_season", "SUM(hr) >= 100", "통산 100홈런 이상을 친", "hit 100+ career home runs"),
    ("ch1500", "batting_season", "SUM(h) >= 1500", "통산 1500안타 이상을 친", "had 1,500+ career hits"),
    ("cw100", "pitching_season", "SUM(w) >= 100", "통산 100승 이상을 거둔", "won 100+ career games"),
    ("csv100", "pitching_season", "SUM(sv) >= 100", "통산 100세이브 이상을 기록한", "saved 100+ career games"),
)


def _ids(con: sqlite3.Connection, sql: str, args: tuple = ()) -> list[str]:
    return [r[0] for r in con.execute(sql, args)]


def generate(con: sqlite3.Connection) -> list[dict]:
    out: list[dict] = []

    def add(pid: str, kind: str, ko: str, en: str, ids: list[str]) -> None:
        ids = sorted(set(ids))
        if MIN_ANSWERS <= len(ids) <= MAX_ANSWERS:
            out.append({"id": pid, "kind": kind, "text": {"ko": ko, "en": en}, "player_ids": ids})

    for key, table, cond, ko, en in SEASON_FEATS:
        # League-wide, all time.
        add(f"{key}-all", f"season-{key}", f"KBO에서 {ko} 선수를 대세요", f"Name a KBO player who {en}",
            _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond}"))
        for d in DECADES:
            lab = decade_label(d)
            add(f"{key}-{d}s", f"season-{key}", f"{lab['ko']}에 {ko} 선수를 대세요",
                f"Name a player who {en} in {lab['en']}",
                _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond} AND season BETWEEN ? AND ?",
                     (d, d + 9)))
        for f in FRANCHISES:
            lab = franchise_label(f)
            add(f"{key}-{f.id}", f"season-{key}", f"{lab['ko']} 소속으로 {ko} 선수를 대세요",
                f"Name a player who {en} for the {lab['en']}",
                _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond} AND franchise_id = ?", (f.id,)))

    for key, table, cond, ko, en in CAREER_FEATS:
        add(f"{key}-all", f"career-{key}", f"KBO 통산 기록: {ko} 선수를 대세요", f"Name a KBO player who {en}",
            _ids(con, f"SELECT player_id FROM {table} GROUP BY player_id HAVING {cond}"))
        for f in FRANCHISES:
            lab = franchise_label(f)
            add(f"{key}-{f.id}", f"career-{key}", f"{lab['ko']}에서만 따져 {ko} 선수를 대세요",
                f"Name a player who {en} with the {lab['en']} alone",
                _ids(con, f"SELECT player_id FROM {table} WHERE franchise_id = ? GROUP BY player_id HAVING {cond}",
                     (f.id,)))

    # Played for both clubs (at least 10 games for each, where games are known).
    stints: dict[str, set[str]] = {}
    for pid, fid in con.execute("""
        SELECT player_id, franchise_id FROM (
          SELECT player_id, franchise_id, SUM(COALESCE(g, 10)) g FROM (
            SELECT player_id, franchise_id, g FROM batting_season UNION ALL
            SELECT player_id, franchise_id, g FROM pitching_season)
          GROUP BY player_id, franchise_id) WHERE g >= 10"""):
        stints.setdefault(fid, set()).add(pid)
    for a, b in combinations(sorted(stints), 2):
        fa, fb = franchise_label(BY_ID[a]), franchise_label(BY_ID[b])
        add(f"both-{a}-{b}", "both", f"{with_gwa(fa['ko'])} {fb['ko']}에서 모두 뛴 선수를 대세요",
            f"Name a player who played for both the {fa['en']} and the {fb['en']}", list(stints[a] & stints[b]))

    # Regulars of a club in a decade (100+ games in a season, or 20+ pitching appearances).
    for f in FRANCHISES:
        for d in DECADES:
            era = f.era(d + 5) or f.era(d)
            if era is None:
                continue
            lab = decade_label(d)
            ids = _ids(con, """
                SELECT player_id FROM batting_season WHERE franchise_id = ? AND season BETWEEN ? AND ? AND g >= 100
                UNION SELECT player_id FROM pitching_season WHERE franchise_id = ? AND season BETWEEN ? AND ?
                AND g >= 30""", (f.id, d, d + 9, f.id, d, d + 9))
            add(f"regular-{f.id}-{d}s", "regular",
                f"{lab['ko']} {era.ko}의 주전 선수를 대세요 (한 시즌 100경기 출전 또는 30경기 등판)",
                f"Name a {era.en} regular from {lab['en']} (100+ games or 30+ pitching appearances in a season)",
                ids)
    return out
