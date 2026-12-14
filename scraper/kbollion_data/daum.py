"""Collect KBO regular-season stat lines (every player, not just qualifiers) from Daum Sports.

    python3 -m kbollion_data.daum                     # 2007-2026 -> data/raw/daum/{season}.json
    python3 -m kbollion_data.daum --seasons 2026 --refresh   # re-pull a live season
    python3 -m kbollion_data.build_db --wiki data/wiki.json --daum-raw data/raw/daum --db kbo.sqlite

Checked 2026-12-14: sports.daum.net/robots.txt disallows only /media-api/ and /prx/, and the Kakao
terms have no automated-collection clause. The record page reads
/api/arms/SPORTS_PERSON_RANK; sorting by games played (batGp / pitGp) lists every player who
appeared, 200 per page (page=1, 2, ...). Seasons before 2007 come back empty.
cpPersonId is KBO's own playerId and statTeam.cpTeamId KBO's team code, so rows line up with the
KBO collector and with franchises.py. A player traded mid-season appears once, under one club.

The stats are KBO's (Daum licenses them): use them to derive trivia answers, never republish tables.
About 80 requests for all seasons, 3 s apart, cached on disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "daum"
RAW = ROOT / "data" / "raw" / "daum"
API = "https://sports.daum.net/api/arms/SPORTS_PERSON_RANK"
UA = "kbollion-trivia-bot/0.3 (non-commercial trivia game)"
DELAY = 3.0
PAGE_SIZE = 200
FIRST_SEASON = 2007

_last = 0.0
_session = requests.Session()
_session.headers["User-Agent"] = UA


def _get(params: dict, refresh: bool) -> list[dict]:
    global _last
    key = json.dumps(params, sort_keys=True)
    path = CACHE / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    for attempt in range(4):
        wait = DELAY - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = _session.get(API, params=params, timeout=30)
            _last = time.monotonic()
            resp.raise_for_status()
            rows = resp.json()["document"]["list"]
            break
        except (requests.RequestException, KeyError, ValueError):
            if attempt == 3:
                raise
            time.sleep(DELAY * 2 ** (attempt + 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def collect_season(season: int, refresh: bool = False) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for kind, sort in (("batting", "batGp"), ("pitching", "pitGp")):
        rows, page = [], 1
        while True:
            batch = _get({"leagueCode": "kbo", "seasonKey": season, "sort": sort, "pageSize": PAGE_SIZE,
                          "page": page}, refresh)
            rows += [r for r in batch if (r.get("stat") or {}).get(sort)]
            if len(batch) < PAGE_SIZE:
                break
            page += 1
        out[kind] = rows
    return out


def records(raw_dir: Path):
    """Canonical build_db records from saved Daum seasons."""
    for path in sorted(raw_dir.glob("*.json")):
        season = int(path.stem)
        data = json.loads(path.read_text(encoding="utf-8"))
        for kind, rows in data.items():
            for r in rows:
                s, team = r["stat"], (r.get("statTeam") or {}).get("cpTeamId")
                if not team or not r.get("cpPersonId"):
                    continue
                birth = r.get("birthDate")
                base = {"kind": kind, "player_id": r["cpPersonId"], "name_ko": r["nameKo"],
                        "name_en": r.get("nameEn"), "season": season, "team": team,
                        "birth_date": f"{birth[:4]}-{birth[4:6]}-{birth[6:8]}" if birth and len(birth) == 8 else None}
                if kind == "batting":
                    yield {**base, "g": s.get("batGp"), "pa": s.get("batPa"), "ab": s.get("batAb"), "r": s.get("batR"),
                           "h": s.get("batH"), "h2": s.get("bat2b"), "h3": s.get("bat3b"), "hr": s.get("batHr"),
                           "rbi": s.get("batRbi"), "sb": s.get("batSb"), "avg": s.get("batAvg") if s.get("batAb") else None}
                else:
                    yield {**base, "g": s.get("pitGp"), "w": s.get("pitW"), "l": s.get("pitL"), "sv": s.get("pitSv"),
                           "hld": s.get("pitHld"), "outs": s.get("pitIp2"), "so": s.get("pitSo"), "bb": s.get("pitBb"),
                           "era": s.get("pitEra") if s.get("pitIp2") else None}


def main(argv: list[str] | None = None) -> None:
    from .collect import parse_seasons

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seasons", default=f"{FIRST_SEASON}-2026")
    ap.add_argument("--refresh", action="store_true", help="ignore the cache (for an in-progress season)")
    args = ap.parse_args(argv)
    RAW.mkdir(parents=True, exist_ok=True)
    for season in parse_seasons(args.seasons):
        data = collect_season(season, args.refresh)
        (RAW / f"{season}.json").write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        print(season, {k: len(v) for k, v in data.items()}, flush=True)


if __name__ == "__main__":
    main()
