"""Build the SQLite store (schema.sql) from season records, whatever the source.

Every source is turned into canonical records first:

  {"kind": "batting" | "pitching", "player_id": str, "name_ko": str, "name_en": str | None,
   "birth_date": "YYYY-MM-DD" | None, "season": int, "team": <KBO team code or franchise id>,
   ...stats}

Batting stats: g pa ab r h h2 h3 hr rbi sb avg.  Pitching stats: g w l sv hld outs so bb era.
Any stat may be missing. Sources:
  --kbo-raw DIR   rows written by kbollion_data.collect (koreabaseball.com column names)
  --csv FILE      canonical records as CSV, one row each (header = the field names above)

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


def build(records: Iterable[dict], db_path: Path) -> sqlite3.Connection:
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
    for pid, p in players.items():
        con.execute("INSERT INTO player (id, name_ko, name_en, birth_date) VALUES (?,?,?,?)",
                    (pid, p["name_ko"], p["name_en"], p["birth_date"]))
    compute_familiarity(con)
    con.commit()
    return con


def compute_familiarity(con: sqlite3.Connection) -> None:
    """Heuristic 0..1 'how many fans would think of this player' score, as a rank percentile.

    Longevity and counting stats drive it, with a boost for players active in the last decade
    (the audience skews toward recent memory). Crowd answer data can replace it later.
    """
    rows = con.execute("""
      WITH bat AS (SELECT player_id, SUM(COALESCE(g,0)) g, SUM(COALESCE(h,0)) h, SUM(COALESCE(hr,0)) hr,
                          MAX(season) last FROM batting_season GROUP BY player_id),
           pit AS (SELECT player_id, SUM(COALESCE(g,0)) g, SUM(COALESCE(w,0)) w, SUM(COALESCE(sv,0)) sv,
                          SUM(COALESCE(so,0)) so, MAX(season) last FROM pitching_season GROUP BY player_id),
           seasons AS (SELECT player_id, COUNT(DISTINCT season) n, MAX(season) last FROM
                          (SELECT player_id, season FROM batting_season UNION ALL
                           SELECT player_id, season FROM pitching_season) GROUP BY player_id)
      SELECT p.id, COALESCE(bat.g,0), COALESCE(bat.h,0), COALESCE(bat.hr,0), COALESCE(pit.g,0),
             COALESCE(pit.w,0), COALESCE(pit.sv,0), COALESCE(pit.so,0), seasons.n, seasons.last
      FROM player p JOIN seasons ON seasons.player_id = p.id
      LEFT JOIN bat ON bat.player_id = p.id LEFT JOIN pit ON pit.player_id = p.id
    """).fetchall()
    if not rows:
        return
    latest = max(r[9] for r in rows)
    raw = []
    for pid, bg, h, hr, pg, w, sv, so, n, last in rows:
        value = max(bg, pg) + 0.5 * h + 3 * hr + 4 * w + 3 * sv + 0.3 * so + 20 * n
        recency = 1.5 if last >= latest - 3 else 1.25 if last >= latest - 10 else 1.0
        raw.append((pid, math.log1p(value) * recency))
    raw.sort(key=lambda t: t[1])
    denom = max(len(raw) - 1, 1)
    con.executemany("INSERT INTO familiarity VALUES (?,?)", [(pid, i / denom) for i, (pid, _) in enumerate(raw)])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kbo-raw", type=Path, action="append", default=[])
    ap.add_argument("--csv", type=Path, action="append", default=[])
    ap.add_argument("--db", type=Path, default=ROOT / "kbo.sqlite")
    args = ap.parse_args(argv)
    if not args.kbo_raw and not args.csv:
        ap.error("give at least one --kbo-raw or --csv source")

    def records() -> Iterator[dict]:
        for d in args.kbo_raw:
            yield from kbo_raw_records(d)
        for f in args.csv:
            yield from csv_records(f)

    con = build(records(), args.db)
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("player", "batting_season", "pitching_season")}
    print(args.db, counts)


if __name__ == "__main__":
    main()
