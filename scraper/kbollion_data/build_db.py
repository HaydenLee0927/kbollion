"""Build the SQLite store (schema.sql) from season records, whatever the source.

Every source is turned into canonical records first:

  {"kind": "batting" | "pitching", "player_id": str, "name_ko": str, "name_en": str | None,
   "birth_date": "YYYY-MM-DD" | None, "season": int, "team": <KBO team code or franchise id>,
   ...stats}

Batting stats: g pa ab r h h2 h3 hr rbi sb avg.  Pitching stats: g w l sv hld outs so bb era.
Any stat may be missing. Sources:
  --kbo-raw DIR   rows written by kbollion_data.collect (koreabaseball.com column names)
  --csv FILE      canonical records as CSV, one row each (header = the field names above)
  --daum-raw DIR  seasons saved by kbollion_data.daum (2007 onward, every player)
  --wiki FILE     data/wiki.json from kbollion_data.wiki (players, stints, attributes, awards; no stats)
  --wikistats FILE  data/wikistats.json from kbollion_data.wikistats (1982-2006 seasons from articles;
                  needs --wiki to join players)

    python3 -m kbollion_data.build_db --csv data/records.csv --db kbo.sqlite
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Iterable, Iterator

from . import daum
from .romanize import split_name
from .franchises import BY_ID, FRANCHISES, franchise_for_code

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schema.sql"
BATTING = ("g", "pa", "ab", "r", "h", "h2", "h3", "hr", "rbi", "sb", "avg")
PITCHING = ("g", "w", "l", "sv", "hld", "outs", "so", "bb", "era")

# koreabaseball.com column -> canonical field
KBO_BATTING = {"G": "g", "PA": "pa", "AB": "ab", "R": "r", "H": "h", "2B": "h2", "3B": "h3", "HR": "hr",
               "RBI": "rbi", "SB": "sb", "AVG": "avg"}
KBO_PITCHING = {"G": "g", "W": "w", "L": "l", "SV": "sv", "HLD": "hld", "IP": "outs", "SO": "so", "BB": "bb",
                "ERA": "era"}


def num(v) -> float | int | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    v = str(v).strip().replace(",", "")
    if v in ("", "-"):
        return None
    try:
        f = float(v)
    except ValueError:
        return None
    return int(f) if f.is_integer() and "." not in v else f


def ip_to_outs(v) -> int | None:
    """'161 1/3' -> 484, '0 2/3' -> 2, '7' -> 21. Already-integer outs pass through via the csv path."""
    if v is None or str(v).strip() in ("", "-"):
        return None
    m = re.fullmatch(r"\s*(\d+)?\s*(?:(\d)/3)?\s*", str(v))
    if not m:
        return None
    return int(m.group(1) or 0) * 3 + int(m.group(2) or 0)


def kbo_raw_records(raw_dir: Path) -> Iterator[dict]:
    for kind, mapping in (("batting", KBO_BATTING), ("pitching", KBO_PITCHING)):
        sub = raw_dir / ("hitter" if kind == "batting" else "pitcher")
        for path in sorted(sub.glob("*.json")):
            for row in json.loads(path.read_text(encoding="utf-8")):
                rec = {"kind": kind, "player_id": row["player_id"], "name_ko": row["name_ko"],
                       "season": int(row["season"]), "team": row["team_code"]}
                for col, field in mapping.items():
                    if col in row:
                        rec[field] = ip_to_outs(row[col]) if field == "outs" else num(row[col])
                yield rec


def csv_records(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            rec = {k: (v.strip() if isinstance(v, str) else v) or None for k, v in row.items()}
            rec["season"] = int(rec["season"])
            for k in BATTING + PITCHING:
                if k in rec:
                    rec[k] = num(rec[k])
            yield rec


def franchise_id(team: str) -> str:
    return team if team in BY_ID else franchise_for_code(team).id


POSITION_GROUPS = {
    "투수": "pitcher", "선발투수": "pitcher", "구원 투수": "pitcher", "포수": "catcher",
    "1루수": "infield", "2루수": "infield", "3루수": "infield", "유격수": "infield", "내야수": "infield",
    "외야수": "outfield", "좌익수": "outfield", "중견수": "outfield", "우익수": "outfield",
}


def load_wiki(con: sqlite3.Connection, bundle: dict, players: dict[str, dict]) -> None:
    """Wikidata players join stat-line players by KBO playerId (P4370/P4371) where Wikidata has it;
    otherwise they keep their Wikidata id."""
    ids = {p["id"]: p.get("kbo_id") or p["id"] for p in bundle["players"]}
    for p in bundle["players"]:
        pid = ids[p["id"]]
        cur = players.setdefault(pid, {"name_ko": p["name_ko"], "name_en": None, "birth_date": None})
        if cur["name_ko"] != p["name_ko"]:  # e.g. '로하스' in box scores, '멜 로하스 주니어' on Wikidata
            cur.setdefault("aliases", set()).add(p["name_ko"])
        cur["name_en"] = cur["name_en"] or p.get("name_en")
        cur["birth_date"] = cur["birth_date"] or p.get("birth_date")
        cur["is_foreign"] = bool(p.get("foreign"))
        cur.setdefault("aliases", set()).update(p.get("aliases", []))
        con.execute("INSERT OR REPLACE INTO player_fame VALUES (?,?)", (pid, p.get("sitelinks", 0)))
        for st in p["stints"]:
            con.execute("INSERT INTO stint VALUES (?,?,?,?)", (pid, st["franchise"], st["first"], st["last"]))
        for a in p["attrs"]:
            if a["kind"] == "position":
                value = POSITION_GROUPS.get(a["ko"])
            elif a["kind"] == "league":
                value = a["id"]
            else:
                value = a["ko"]
            if value:
                con.execute("INSERT OR IGNORE INTO player_attr VALUES (?,?,?)", (pid, a["kind"], value))
    for a in bundle["awards"]:
        pid = ids.get(a["player_id"], a["player_id"])
        if pid not in players:  # name-only placeholder from the award pages
            players[pid] = {"name_ko": a["name_ko"], "name_en": None, "birth_date": None}
        con.execute("INSERT INTO award VALUES (?,?,?,?)", (pid, a["season"], a["award"], a["franchise"]))


def build(records: Iterable[dict], db_path: Path, wiki: dict | None = None) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    for f in FRANCHISES:
        con.execute("INSERT INTO franchise VALUES (?,?,?,?)", (f.id, f.current.ko, f.current.en, int(f.active)))
        for e in f.eras:
            con.execute("INSERT INTO franchise_name VALUES (?,?,?,?,?)", (f.id, e.ko, e.en, e.first, e.last))
    players: dict[str, dict] = {}
    for rec in records:
        pid = str(rec["player_id"])
        p = players.setdefault(pid, {"name_ko": rec["name_ko"], "name_en": None, "birth_date": None})
        p["name_en"] = rec.get("name_en") or p["name_en"]
        p["birth_date"] = rec.get("birth_date") or p["birth_date"]
        fid = franchise_id(rec["team"])
        if rec["kind"] == "batting":
            cols = BATTING
            table = "batting_season"
        elif rec["kind"] == "pitching":
            cols = PITCHING
            table = "pitching_season"
        else:
            raise ValueError(f"unknown kind {rec['kind']!r}")
        con.execute(
            f"INSERT OR REPLACE INTO {table} (player_id, season, franchise_id, {', '.join(cols)}) "
            f"VALUES (?,?,?{',?' * len(cols)})",
            (pid, rec["season"], fid, *(rec.get(c) for c in cols)),
        )
    if wiki:
        load_wiki(con, wiki, players)
    for pid, p in players.items():
        con.execute("INSERT INTO player (id, name_ko, name_en, birth_date, is_foreign) VALUES (?,?,?,?,?)",
                    (pid, p["name_ko"], p["name_en"], p["birth_date"],
                     # Wikidata nationality when known, else: no Korean surname -> foreign player
                     int(p["is_foreign"] if "is_foreign" in p else split_name(p["name_ko"]) is None)))
        for alias in sorted(p.get("aliases", ())):
            con.execute("INSERT INTO player_alias VALUES (?,?)", (pid, alias))
    compute_familiarity(con)
    con.commit()
    return con


def compute_familiarity(con: sqlite3.Connection) -> None:
    """Heuristic 0..1 'how many fans would think of this player' score, as a rank percentile.

    Combines whatever the sources give: longevity and counting stats (with a boost for recent
    players, since the audience skews toward recent memory), awards, and the number of Wikipedia
    editions with an article on the player. Crowd answer data can replace it later.
    """
    rows = con.execute("""
      WITH bat AS (SELECT player_id, SUM(COALESCE(g,0)) g, SUM(COALESCE(h,0)) h, SUM(COALESCE(hr,0)) hr
                   FROM batting_season GROUP BY player_id),
           pit AS (SELECT player_id, SUM(COALESCE(g,0)) g, SUM(COALESCE(w,0)) w, SUM(COALESCE(sv,0)) sv,
                          SUM(COALESCE(so,0)) so FROM pitching_season GROUP BY player_id),
           seasons AS (SELECT player_id, COUNT(DISTINCT season) n, MAX(season) last FROM
                          (SELECT player_id, season FROM batting_season UNION ALL
                           SELECT player_id, season FROM pitching_season UNION ALL
                           SELECT player_id, season FROM award UNION ALL
                           SELECT player_id, COALESCE(last_season, first_season) FROM stint
                           WHERE COALESCE(last_season, first_season) IS NOT NULL) GROUP BY player_id),
           aw AS (SELECT player_id, COUNT(*) n FROM award GROUP BY player_id)
      SELECT p.id, COALESCE(bat.g,0), COALESCE(bat.h,0), COALESCE(bat.hr,0), COALESCE(pit.g,0),
             COALESCE(pit.w,0), COALESCE(pit.sv,0), COALESCE(pit.so,0), COALESCE(seasons.n,0), seasons.last,
             COALESCE(aw.n,0), COALESCE(fame.sitelinks,0)
      FROM player p LEFT JOIN seasons ON seasons.player_id = p.id
      LEFT JOIN bat ON bat.player_id = p.id LEFT JOIN pit ON pit.player_id = p.id
      LEFT JOIN aw ON aw.player_id = p.id LEFT JOIN player_fame fame ON fame.player_id = p.id
    """).fetchall()
    if not rows:
        return
    latest = max((r[9] for r in rows if r[9]), default=0)
    raw = []
    for pid, bg, h, hr, pg, w, sv, so, n, last, awards, links in rows:
        stats = max(bg, pg) + 0.5 * h + 3 * hr + 4 * w + 3 * sv + 0.3 * so + 20 * n
        recency = 1.0
        if last and latest:
            recency = 1.5 if last >= latest - 3 else 1.25 if last >= latest - 10 else 1.0
        value = math.log1p(stats) * recency + 2.0 * math.log1p(links) + 1.2 * math.log1p(awards)
        raw.append((pid, value))
    raw.sort(key=lambda t: t[1])
    denom = max(len(raw) - 1, 1)
    con.executemany("INSERT INTO familiarity VALUES (?,?)", [(pid, i / denom) for i, (pid, _) in enumerate(raw)])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kbo-raw", type=Path, action="append", default=[])
    ap.add_argument("--csv", type=Path, action="append", default=[])
    ap.add_argument("--daum-raw", type=Path, action="append", default=[])
    ap.add_argument("--wiki", type=Path)
    ap.add_argument("--wikistats", type=Path)
    ap.add_argument("--db", type=Path, default=ROOT / "kbo.sqlite")
    args = ap.parse_args(argv)
    if not (args.kbo_raw or args.csv or args.daum_raw or args.wiki):
        ap.error("give at least one --kbo-raw, --daum-raw, --csv or --wiki source")

    wiki = json.loads(args.wiki.read_text(encoding="utf-8")) if args.wiki else None
    kbo_ids = {p["id"]: p.get("kbo_id") or p["id"] for p in (wiki or {}).get("players", [])}

    def records() -> Iterator[dict]:
        if args.wikistats:  # first, so KBO/Daum rows for the same season replace them
            for r in json.loads(args.wikistats.read_text(encoding="utf-8")):
                yield {**r, "player_id": kbo_ids.get(r["player_id"], r["player_id"])}
        for d in args.kbo_raw:
            yield from kbo_raw_records(d)
        for f in args.csv:
            yield from csv_records(f)
        for d in args.daum_raw:
            yield from daum.records(d)

    con = build(records(), args.db, wiki)
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("player", "batting_season", "pitching_season", "stint", "award", "player_attr")}
    print(args.db, counts)


if __name__ == "__main__":
    main()
