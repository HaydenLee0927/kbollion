"""Season stat lines from Korean Wikipedia player articles, to cover 1982-2006 (Daum starts in 2007).

    python3 -m kbollion_data.wikistats      # reads data/wiki.json, writes data/wikistats.json
    python3 -m kbollion_data.build_db --wiki data/wiki.json --wikistats data/wikistats.json \\
        --daum-raw data/raw/daum --db kbo.sqlite

Most KBO player articles carry the standard yearly record table:
  batting:  연도 소속 나이 출장 타석 타수 득점 안타 2루타 3루타 홈런 타점 도루 ... 타율 ...
  pitching: 연도 소속 나이 승리 패전 승률 평자책 출장 선발 완투 완봉 세이브 홀드 이닝 ... 탈삼진 ...
Rows for other leagues (주니치, NPB 통산, ...) are dropped by requiring a KBO club in 소속.
Only players born before 1990 are fetched (later players debuted after 2007, which Daum covers),
and only seasons before 2007 are kept, so Daum stays the source wherever it has data.
Wikitext is fetched 50 articles per API request (the REST HTML endpoint rate-limits a sequential
page-by-page crawl hard), converted to simple HTML tables, and cached under .cache/wiki.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

from . import wiki

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "wikistats.json"
LAST_SEASON = 2006

# Header spellings vary between articles; the first match wins.
BATTING = {"g": ("출장", "경기", "경기수"), "pa": ("타석",), "ab": ("타수",), "r": ("득점",), "h": ("안타",),
           "h2": ("2루타",), "h3": ("3루타",), "hr": ("홈런",), "rbi": ("타점",), "sb": ("도루",), "avg": ("타율",)}
PITCHING = {"w": ("승리", "승"), "l": ("패전", "패"), "era": ("평자책", "평균자책점", "평균자책", "방어율", "ERA"),
            "g": ("출장", "경기", "경기수"), "sv": ("세이브", "세"), "hld": ("홀드", "홀"), "outs": ("이닝", "투구이닝", "IP"),
            "bb": ("볼넷",), "so": ("탈삼진", "삼진")}
YEAR_HEADERS = ("연도", "년도", "시즌", "년")
TEAM_HEADERS = ("소속", "팀", "팀명", "구단", "소속팀")


def _num(text: str):
    t = re.sub(r"\[.*?\]", "", text).strip().replace(",", "")
    if not t or set(t) <= {"-", "–"}:
        return None
    try:
        return float(t) if "." in t else int(t)
    except ValueError:
        return None


def _outs(text: str):
    """Wikipedia writes innings as 262.2 meaning 262 2/3."""
    m = re.fullmatch(r"(\d+)(?:\.(\d))?", re.sub(r"\[.*?\]", "", text).strip().replace(",", ""))
    return int(m.group(1)) * 3 + int(m.group(2) or 0) if m else None


API = "https://ko.wikipedia.org/w/api.php"
BATCH = 50


def fetch_wikitext(titles: list[str]) -> dict[str, str]:
    """{requested title: wikitext}, following redirects, 50 titles per request."""
    out: dict[str, str] = {}
    for i in range(0, len(titles), BATCH):
        chunk = titles[i:i + BATCH]
        data = json.loads(wiki._get(API, {
            "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "redirects": "1",
            "format": "json", "formatversion": "2", "titles": "|".join(chunk)}, post=True))
        q = data["query"]
        back = {t: t for t in chunk}
        for step in ("normalized", "redirects"):
            for m in q.get(step, []):
                for orig, cur in list(back.items()):
                    if cur == m["from"]:
                        back[orig] = m["to"]
        texts = {p["title"]: p["revisions"][0]["slots"]["main"]["content"]
                 for p in q["pages"] if p.get("revisions")}
        for orig, cur in back.items():
            if cur in texts:
                out[orig] = texts[cur]
        print(f"{min(i + BATCH, len(titles))}/{len(titles)} articles", file=sys.stderr, flush=True)
    return out


def _clean(text: str) -> str:
    text = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"<br\s*/?>", "", text)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    for _ in range(3):  # {{Color|red|8}} -> 8 (innermost first)
        text = re.sub(r"\{\{[^{}]*?\|([^{}|]*)\}\}", r"\1", text)
        text = re.sub(r"\{\{[^{}|]*\}\}", "", text)
    return re.sub(r"'{2,}", "", text).strip()


def _cell(raw: str, tag: str) -> str:
    raw = _clean(raw)
    attrs = ""
    if "|" in raw:
        a, b = raw.split("|", 1)
        if "=" in a:
            attrs, raw = a, b
    span = " ".join(f'{k}="{v}"' for k, v in re.findall(r"(rowspan|colspan)\s*=\s*\"?(\d+)", attrs))
    return f"<{tag} {span}>{html.escape(raw.strip())}</{tag}>"


def wikitext_tables(text: str) -> str:
    """Render the wikitext tables of an article as plain HTML tables (enough for parse_page)."""
    parts = []
    for body in re.findall(r"^\{\|(.*?)^\|\}", text, flags=re.S | re.M):
        rows = []
        for chunk in re.split(r"^\|-.*$", body, flags=re.M)[1:]:
            cells = []
            for line in chunk.strip().splitlines():
                if line.startswith("!"):
                    cells += [_cell(c, "th") for c in line[1:].split("!!")]
                elif line.startswith("|") and not line.startswith("|+"):
                    cells += [_cell(c, "td") for c in line[1:].split("||")]
            if cells:
                rows.append("<tr>" + "".join(cells) + "</tr>")
        parts.append('<table class="wikitable">' + "".join(rows) + "</table>")
    return "".join(parts)


def parse_page(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for table in soup.select("table.wikitable"):
        g = wiki.grid(table)
        if not g:
            continue
        header = [re.sub(r"\s+", "", c.get_text(" ", strip=True)) for c in g[0]]
        team_col = next((i for i, h in enumerate(header) if h in TEAM_HEADERS), None)
        if not header or header[0] not in YEAR_HEADERS or team_col is None:
            continue
        if "타수" in header and "안타" in header:
            kind, mapping = "batting", BATTING
        elif any(h in header for h in PITCHING["outs"]) and any(h in header for h in PITCHING["w"]):
            kind, mapping = "pitching", PITCHING
        else:
            continue
        cols = {}
        for field, names in mapping.items():
            i = next((header.index(n) for n in names if n in header), None)
            if i is not None:
                cols[field] = i
        for row in g[1:]:
            if len(row) <= max(cols.values(), default=0):
                continue
            m = re.match(r"\s*((?:19|20)\d\d)", row[0].get_text(" ", strip=True))
            if not m:
                continue  # totals ("KBO 통산"), blank rows
            season = int(m.group(1))
            fid = wiki.team_id(row[team_col].get_text(" ", strip=True))
            if fid is None or not 1982 <= season <= LAST_SEASON:
                continue
            rec = {"kind": kind, "season": season, "team": fid}
            for field, i in cols.items():
                text = row[i].get_text(" ", strip=True)
                rec[field] = _outs(text) if field == "outs" else _num(text)
            out.append(rec)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wiki", type=Path, default=wiki.OUT)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    players = json.loads(args.wiki.read_text(encoding="utf-8"))["players"]
    todo = [p for p in players if p.get("kowiki") and (not p.get("birth_date") or p["birth_date"] < "1990")]
    texts = fetch_wikitext(sorted({p["kowiki"] for p in todo}))
    records = []
    for p in todo:
        if p["kowiki"] not in texts:
            continue
        try:
            rows = parse_page(wikitext_tables(texts[p["kowiki"]]))
        except Exception as e:  # one odd article shouldn't stop the run
            print(f"skip {p['kowiki']}: {e}", file=sys.stderr)
            continue
        for r in rows:
            records.append({**r, "player_id": p["id"], "name_ko": p["name_ko"]})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(records, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{args.out}: {len(records)} season rows from {len(todo)} pages")


if __name__ == "__main__":
    main()
