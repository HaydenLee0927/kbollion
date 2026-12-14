"""Open-data source: Wikidata (CC0) for players and clubs, Korean Wikipedia (CC BY-SA) for awards.

    python3 -m kbollion_data.wiki            # writes data/wiki.json (cached under .cache/wiki)
    python3 -m kbollion_data.build_db --wiki data/wiki.json --db kbo.sqlite

What it gives:
- Wikidata: every person with "member of sports team" (P54) pointing at a KBO club, with Korean and
  English labels and aliases, birth date, positions, schools, birthplace, nationality, other pro
  leagues (MLB/NPB), and their sitelink count as a fame signal. Stint years are only sometimes given.
- Wikipedia: yearly winners of MVP, Rookie of the Year, Golden Glove (by position) and the stat
  titles (batting average, HR, RBI, runs, SB, ERA, strikeouts, saves, holds).
No season stat lines: Wikipedia doesn't keep those for every player.

Both sites ask for a descriptive User-Agent and modest request rates; Wikipedia answers 429 with a
Retry-After, which `_get` honours. Everything is cached, so a re-run makes no requests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from .franchises import FRANCHISES

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "wiki"
OUT = ROOT / "data" / "wiki.json"
UA = "kbollion-trivia-bot/0.3 (non-commercial trivia game; python-requests)"
SPARQL = "https://query.wikidata.org/sparql"
DELAY = 2.0

# Wikidata items for KBO clubs -> franchise id. Renamed clubs mostly share one item (Kia covers Haitai).
TEAM_ITEMS = {
    "Q490046": "hanwha", "Q490377": "lg", "Q31180812": "lg", "Q495346": "lotte", "Q490418": "samsung",
    "Q487215": "doosan", "Q490621": "kia", "Q31180851": "kia", "Q490639": "ssg", "Q105636368": "ssg",
    "Q486862": "nc", "Q3023347": "kt", "Q490137": "kiwoom", "Q11286365": "hyundai", "Q18566077": "hyundai",
    "Q18604678": "hyundai", "Q18604679": "hyundai", "Q626391": "ssangbangwool",
}
LEAGUES = {"Q1163715": "mlb", "Q465469": "mlb", "Q858082": "mlb", "Q745287": "npb", "Q1053900": "npb"}
SOUTH_KOREA = "Q884"

# Korean Wikipedia award pages: (page title, award code). Single winner per year unless tied.
TITLE_PAGES = (
    ("KBO MVP", "MVP"), ("KBO 신인상", "ROY"), ("KBO 타율상", "AVG"), ("KBO 홈런상", "HR"),
    ("KBO 타점상", "RBI"), ("KBO 득점상", "R"), ("KBO 도루상", "SB"), ("KBO 평균자책점상", "ERA"),
    ("KBO 탈삼진상", "SO"), ("KBO 세이브상", "SV"), ("KBO 홀드상", "HLD"),
)
GOLDEN_GLOVE_PAGE = "KBO 골든글러브"
# Golden Glove data rows: year, P, C, 1B, 2B, 3B, SS, OF, OF, OF, (spacer), DH
GG_COLUMNS = {1: "P", 2: "C", 3: "1B", 4: "2B", 5: "3B", 6: "SS", 7: "OF", 8: "OF", 9: "OF"}

_last = 0.0
_session = requests.Session()
_session.headers["User-Agent"] = UA


def _get(url: str, params: dict | None = None, post: bool = False) -> str:
    key = url + "?" + urllib.parse.urlencode(sorted((params or {}).items()))
    path = CACHE / (hashlib.sha256(key.encode()).hexdigest()[:24])
    if path.exists():
        return path.read_text(encoding="utf-8")
    global _last
    for attempt in range(8):
        wait = DELAY - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        resp = (_session.post(url, data=params, timeout=120) if post
                else _session.get(url, params=params, timeout=120))
        _last = time.monotonic()
        if resp.status_code in (429, 503):
            print(f"{resp.status_code}, waiting", file=sys.stderr)
            time.sleep(int(resp.headers.get("retry-after", 30)) + 1)
            continue
        resp.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(resp.text, encoding="utf-8")
        return resp.text
    raise RuntimeError(f"gave up on {url} after repeated rate limiting")


def sparql(query: str) -> list[dict]:
    data = json.loads(_get(SPARQL, {"query": query, "format": "json"}, post=True))
    return [{k: v["value"].rsplit("/", 1)[-1] if v["type"] == "uri" else v["value"] for k, v in b.items()}
            for b in data["results"]["bindings"]]


def wiki_html(title: str, lang: str = "ko") -> str:
    return _get(f"https://{lang}.wikipedia.org/api/rest_v1/page/html/"
                + urllib.parse.quote(title.replace(" ", "_"), safe=""))


def clean_label(label: str | None) -> str | None:
    """'김성한 (야구 선수)' -> '김성한'."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", label).strip() if label else None


TEAMS_VALUES = " ".join(f"wd:{q}" for q in TEAM_ITEMS)


def fetch_players() -> dict[str, dict]:
    players: dict[str, dict] = {}
    for r in sparql(f"""
      SELECT DISTINCT ?p ?ko ?en ?birth ?links ?kowiki WHERE {{
        VALUES ?team {{ {TEAMS_VALUES} }} ?p wdt:P54 ?team .
        ?p wikibase:sitelinks ?links .
        OPTIONAL {{ ?p rdfs:label ?ko FILTER(lang(?ko) = "ko") }}
        OPTIONAL {{ ?p rdfs:label ?en FILTER(lang(?en) = "en") }}
        OPTIONAL {{ ?p wdt:P569 ?birth }}
        OPTIONAL {{ ?kowiki schema:about ?p ; schema:isPartOf <https://ko.wikipedia.org/> }}
      }}"""):
        name_ko = clean_label(r.get("ko"))
        if not name_ko:
            continue  # no Korean name: can't be answered in the Korean game
        p = players.setdefault(r["p"], {
            "id": r["p"], "name_ko": name_ko, "name_en": clean_label(r.get("en")),
            "birth_date": (r.get("birth") or "")[:10] or None, "sitelinks": int(r["links"]),
            "kowiki": urllib.parse.unquote(r["kowiki"]).replace("_", " ") if r.get("kowiki") else None,
            "aliases": [], "stints": [], "attrs": [], "foreign": None, "kbo_id": None,
        })
        p["birth_date"] = p["birth_date"] or ((r.get("birth") or "")[:10] or None)

    for r in sparql(f"""
      SELECT ?p ?team ?start ?end WHERE {{
        VALUES ?team {{ {TEAMS_VALUES} }}
        ?p p:P54 ?st . ?st ps:P54 ?team .
        OPTIONAL {{ ?st pq:P580 ?start }} OPTIONAL {{ ?st pq:P582 ?end }}
      }}"""):
        if r["p"] in players:
            players[r["p"]]["stints"].append({
                "franchise": TEAM_ITEMS[r["team"]],
                "first": int(r["start"][:4]) if r.get("start") else None,
                "last": int(r["end"][:4]) if r.get("end") else None,
            })

    for r in sparql(f"""
      SELECT DISTINCT ?p ?alias WHERE {{
        VALUES ?team {{ {TEAMS_VALUES} }} ?p wdt:P54 ?team .
        ?p skos:altLabel ?alias FILTER(lang(?alias) IN ("ko", "en"))
      }}"""):
        if r["p"] in players:
            players[r["p"]]["aliases"].append(clean_label(r["alias"]))

    attr_queries = {
        "position": "?p wdt:P413 ?v",
        "school": "?p wdt:P69 ?v",
        "birthplace": "?p wdt:P19 ?v",
    }
    for kind, pattern in attr_queries.items():
        for r in sparql(f"""
          SELECT DISTINCT ?p ?v ?vko WHERE {{
            VALUES ?team {{ {TEAMS_VALUES} }} ?p wdt:P54 ?team .
            {pattern} . ?v rdfs:label ?vko FILTER(lang(?vko) = "ko")
          }}"""):
            if r["p"] in players:
                players[r["p"]]["attrs"].append({"kind": kind, "id": r["v"], "ko": clean_label(r["vko"])})

    for r in sparql(f"""
      SELECT DISTINCT ?p ?league WHERE {{
        VALUES ?team {{ {TEAMS_VALUES} }} ?p wdt:P54 ?team .
        VALUES ?league {{ {" ".join("wd:" + q for q in LEAGUES)} }}
        ?p wdt:P54 ?t . ?t wdt:P118 ?league .
      }}"""):
        if r["p"] in players:
            players[r["p"]]["attrs"].append({"kind": "league", "id": LEAGUES[r["league"]], "ko": None})

    for r in sparql(f"""
      SELECT DISTINCT ?p ?c WHERE {{
        VALUES ?team {{ {TEAMS_VALUES} }} ?p wdt:P54 ?team .
        ?p wdt:P27 ?c
      }}"""):
        if r["p"] in players:
            p = players[r["p"]]
            p["foreign"] = (p["foreign"] if p["foreign"] is False else True) and r["c"] != SOUTH_KOREA
    # KBO's own player id (P4370 hitter / P4371 pitcher) joins Wikidata to KBO/Daum stat lines.
    # Players with an id but no KBO club claim are added too.
    for r in sparql("""
      SELECT DISTINCT ?p ?id ?ko ?en ?birth ?links ?kowiki WHERE {
        { ?p wdt:P4370 ?id } UNION { ?p wdt:P4371 ?id }
        ?p wikibase:sitelinks ?links .
        OPTIONAL { ?kowiki schema:about ?p ; schema:isPartOf <https://ko.wikipedia.org/> }
        OPTIONAL { ?p rdfs:label ?ko FILTER(lang(?ko) = "ko") }
        OPTIONAL { ?p rdfs:label ?en FILTER(lang(?en) = "en") }
        OPTIONAL { ?p wdt:P569 ?birth }
      }"""):
        if r["p"] not in players:
            if not r.get("ko"):
                continue
            players[r["p"]] = _blank_player(r["p"], clean_label(r["ko"]), name_en=clean_label(r.get("en")),
                                            birth_date=(r.get("birth") or "")[:10] or None,
                                            sitelinks=int(r["links"]))
        players[r["p"]]["kbo_id"] = r["id"]
        if r.get("kowiki") and not players[r["p"]]["kowiki"]:
            players[r["p"]]["kowiki"] = urllib.parse.unquote(r["kowiki"]).replace("_", " ")
    for p in players.values():
        p["aliases"] = sorted({a for a in p["aliases"] if a and a not in (p["name_ko"], p["name_en"])})
        # Dedupe attrs, keep one entry per (kind, id).
        p["attrs"] = list({(a["kind"], a["id"]): a for a in p["attrs"]}.values())
    return players


# ---------------------------------------------------------------- Wikipedia award tables

def grid(table) -> list[list]:
    """Expand rowspan/colspan so every row lists the cell objects under each column."""
    out, pending = [], {}
    for tr in table.select("tr"):
        row, col = [], 0
        cells = iter(tr.find_all(["th", "td"], recursive=False))
        while True:
            if col in pending:
                cell, left = pending[col]
                row.append(cell)
                if left > 1:
                    pending[col] = (cell, left - 1)
                else:
                    del pending[col]
                col += 1
                continue
            c = next(cells, None)
            if c is None:
                if any(k >= col for k in pending):
                    continue
                break
            span, rs = int(c.get("colspan", 1) or 1), int(c.get("rowspan", 1) or 1)
            for _ in range(span):
                row.append(c)
                if rs > 1:
                    pending[col] = (c, rs - 1)
                col += 1
        out.append(row)
    return out


def _team_lookup() -> dict[str, str]:
    names: dict[str, str] = {}
    for f in FRANCHISES:
        for n in f.names():
            names[n.lower().replace(" ", "")] = f.id
    names.update({"현대": "hyundai", "태평양": "hyundai", "넥센": "kiwoom", "kt": "kt", "sk": "ssg"})
    return names


TEAMS = _team_lookup()


def team_id(text: str) -> str | None:
    t = re.sub(r"\[.*?\]", "", text).strip().lower().replace(" ", "")
    if t in TEAMS:
        return TEAMS[t]
    # Prefix only: '요미우리 자이언츠' must not match Lotte's nickname '자이언츠'.
    for name, fid in sorted(TEAMS.items(), key=lambda kv: -len(kv[0])):
        if name and t.startswith(name):
            return fid
    return None


def _links(cell) -> list[str]:
    out = []
    for a in cell.select("a[rel='mw:WikiLink']"):
        href = a.get("href", "")
        if "redlink=1" in href or not href.startswith("./"):
            continue
        out.append(urllib.parse.unquote(href[2:].split("#")[0]).replace("_", " "))
    return out


def _names(cell) -> list[str]:
    text = re.sub(r"\[\s*\d+\s*\]", "", cell.get_text(" ", strip=True))
    return [clean_label(n.strip()) for n in re.split(r"[·,/]", text) if n.strip() and n.strip() != "-"]


def _year(text: str) -> int | None:
    m = re.search(r"(19[89]\d|20\d\d)", text)
    return int(m.group(1)) if m else None


def fetch_awards() -> list[dict]:
    """Rows of {season, award, name_ko, kowiki (link title or None), franchise}."""
    rows: list[dict] = []
    for title, award in TITLE_PAGES:
        soup = BeautifulSoup(wiki_html(title), "html.parser")
        table = soup.select_one("table.wikitable")
        g = grid(table)
        header = [c.get_text(strip=True) for c in g[0]]
        name_col = next(i for i, h in enumerate(header) if h in ("이름", "수상자", "선수명"))
        team_col = next(i for i, h in enumerate(header) if h.startswith("소속"))
        for r in g[1:]:
            if len(r) <= max(name_col, team_col):
                continue
            season = _year(r[0].get_text(" ", strip=True))
            if season is None:
                continue
            links, names = _links(r[name_col]), _names(r[name_col])
            fid = team_id(r[team_col].get_text(" ", strip=True))
            for i, name in enumerate(names):
                if not name or len(name) > 15 or re.search(r"\d", name):
                    continue  # notes such as "2000년부터 득점상 신설"
                rows.append({"season": season, "award": award, "name_ko": name,
                             "kowiki": links[i] if i < len(links) and len(links) == len(names) else None,
                             "franchise": fid})
    soup = BeautifulSoup(wiki_html(GOLDEN_GLOVE_PAGE), "html.parser")
    g = grid(soup.select_one("table.wikitable"))
    for r in g[1:]:
        season = _year(r[0].get_text(" ", strip=True)) if r else None
        if season is None:
            continue
        cols = dict(GG_COLUMNS)
        cols[len(r) - 1] = "DH"
        for i, pos in cols.items():
            if i >= len(r) or (pos == "DH" and i <= 9):
                continue
            cell = r[i]
            text = re.sub(r"\[\s*\d+\s*\]", "", cell.get_text(" ", strip=True))
            m = re.fullmatch(r"(.+?)\s*\((.+?)\)", text)
            if not m:
                continue
            links = _links(cell)
            rows.append({"season": season, "award": f"GG_{pos}", "name_ko": clean_label(m.group(1)),
                         "kowiki": links[0] if links else None, "franchise": team_id(m.group(2))})
    return rows


def _blank_player(pid: str, name_ko: str, **kw) -> dict:
    return {"id": pid, "name_ko": name_ko, "name_en": None, "birth_date": None, "sitelinks": 0, "kowiki": None,
            "aliases": [], "stints": [], "attrs": [], "foreign": None, "kbo_id": None, **kw}


def add_award_only_players(awards: list[dict], players: dict[str, dict]) -> None:
    """Winners whose Wikidata item lacks a KBO club claim (e.g. 선동열): look them up by article."""
    known = {p["kowiki"] for p in players.values() if p["kowiki"]}
    titles = sorted({a["kowiki"] for a in awards if a["kowiki"] and a["kowiki"] not in known})
    for i in range(0, len(titles), 50):
        values = " ".join("<https://ko.wikipedia.org/wiki/" + urllib.parse.quote(t.replace(" ", "_")) + ">"
                          for t in titles[i:i + 50])
        for r in sparql(f"""
          SELECT DISTINCT ?article ?p ?ko ?en ?birth ?links WHERE {{
            VALUES ?article {{ {values} }}
            ?article schema:about ?p . ?p wikibase:sitelinks ?links .
            OPTIONAL {{ ?p rdfs:label ?ko FILTER(lang(?ko) = "ko") }}
            OPTIONAL {{ ?p rdfs:label ?en FILTER(lang(?en) = "en") }}
            OPTIONAL {{ ?p wdt:P569 ?birth }}
          }}"""):
            if r["p"] in players:
                continue
            title = urllib.parse.unquote(r["article"]).replace("_", " ")
            players[r["p"]] = _blank_player(
                r["p"], clean_label(r.get("ko")) or clean_label(title), name_en=clean_label(r.get("en")),
                birth_date=(r.get("birth") or "")[:10] or None, sitelinks=int(r["links"]), kowiki=title)


def resolve_awards(awards: list[dict], players: dict[str, dict]) -> list[dict]:
    """Attach a player id to each award row: Wikipedia link, then unique name on that club, then a
    name-only placeholder player so the answer still counts."""
    add_award_only_players(awards, players)
    by_wiki = {p["kowiki"]: pid for pid, p in players.items() if p["kowiki"]}
    by_name: dict[str, list[str]] = {}
    for pid, p in players.items():
        for n in {p["name_ko"], *p["aliases"]}:
            by_name.setdefault(n, []).append(pid)
        if p["foreign"] and " " in p["name_ko"]:
            by_name.setdefault(p["name_ko"].split()[-1], []).append(pid)  # '폰세' for '코디 폰세'

    def plays_for(pid: str, fid: str | None) -> bool:
        return fid is None or any(s["franchise"] == fid for s in players[pid]["stints"])

    out = []
    for a in awards:
        pid = by_wiki.get(a["kowiki"]) if a["kowiki"] else None
        if pid is None:
            cands = [c for c in dict.fromkeys(by_name.get(a["name_ko"], [])) if plays_for(c, a["franchise"])]
            anyone = list(dict.fromkeys(by_name.get(a["name_ko"], [])))
            pid = cands[0] if len(cands) == 1 else anyone[0] if len(anyone) == 1 else None
        if pid is None:
            pid = f"name:{a['name_ko']}:{a['franchise']}"
            players.setdefault(pid, _blank_player(pid, a["name_ko"]))
        out.append({**a, "player_id": pid})
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    players = fetch_players()
    print(f"wikidata: {len(players)} players", file=sys.stderr)
    awards = resolve_awards(fetch_awards(), players)
    missing = [a for a in awards if a["player_id"].startswith("name:")]
    print(f"wikipedia: {len(awards)} award rows, {len(missing)} winners matched by name only",
          file=sys.stderr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"players": list(players.values()), "awards": awards}, ensure_ascii=False,
                                   indent=0) + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
