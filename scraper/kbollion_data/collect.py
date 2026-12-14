"""Collector for koreabaseball.com season records (regular season, every player on every roster).

!! koreabaseball.com's robots.txt disallows all crawlers, and the site states that automated
!! collection without prior approval is prohibited. This collector refuses to run unless you pass
!! --i-have-permission, meaning you have KBO's approval. Do not run it otherwise.

How the pages work (checked against the live site on 2026-12-14):
- /Record/Player/HitterBasic/Basic1.aspx and /Record/Player/PitcherBasic/Basic1.aspx are ASP.NET
  WebForms pages. The unfiltered view lists only qualified players.
- Changing the season dropdown is a postback that refreshes the team dropdown (historical teams
  appear, e.g. 1995: OB, 해태, 태평양, 쌍방울). Changing the team then lists every player on that
  roster, qualified or not. Rosters over 30 rows page via ucPager$btnNo{n} postbacks.
- Player links carry the KBO playerId (…Detail/Basic.aspx?playerId=62404).

Output: data/raw/kbo/{hitter,pitcher}/{season}.json, a list of rows:
  {"player_id", "name_ko", "team_code", "team_name_ko", "season", <stat columns as shown>}
`build_db` turns these into SQLite.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://www.koreabaseball.com"
PAGES = {
    "hitter": "/Record/Player/HitterBasic/Basic1.aspx",
    "pitcher": "/Record/Player/PitcherBasic/Basic1.aspx",
}
CTL = "ctl00$ctl00$ctl00$cphContents$cphContents$cphContents$"
F_SEASON = CTL + "ddlSeason$ddlSeason"
F_TEAM = CTL + "ddlTeam$ddlTeam"
F_SERIES = CTL + "ddlSeries$ddlSeries"
PAGER = CTL + "ucPager$btnNo{}"

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "kbo"
RAW = ROOT / "data" / "raw" / "kbo"
DELAY_SECONDS = 3.0
HEADERS = {"User-Agent": "kbollion-data/0.2 (personal non-commercial trivia project)"}
PLAYER_ID = re.compile(r"playerId=(\d+)")


class Fetcher:
    """Throttled session with an on-disk cache keyed by what a page means, not its form bytes.

    ViewState differs on every response, so caching by form would never hit. Instead each page is
    keyed by (kind, season, team, page); `refresh` bypasses the cache for re-runs of a live season.
    """

    def __init__(self, delay: float = DELAY_SECONDS, refresh: bool = False):
        self.delay = delay
        self.refresh = refresh
        self.requests = 0
        self._last = 0.0
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def _path(self, key: str) -> Path:
        return CACHE / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".html")

    def get(self, key: str, url: str, form: dict | None = None) -> str:
        path = self._path(key)
        if path.exists() and not self.refresh:
            return path.read_text(encoding="utf-8")
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(4):
            try:
                resp = (self.session.post(url, data=form, timeout=30) if form is not None
                        else self.session.get(url, timeout=30))
                resp.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(self.delay * 2 ** (attempt + 1))
        self._last = time.monotonic()
        self.requests += 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(resp.text, encoding="utf-8")
        return resp.text


def form_state(html: str) -> dict:
    """Hidden fields plus the currently selected value of every dropdown."""
    soup = BeautifulSoup(html, "html.parser")
    form = {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden][name]")}
    for sel in soup.select("select[name]"):
        opt = sel.select_one("option[selected]") or sel.select_one("option")
        form[sel["name"]] = opt.get("value", "") if opt else ""
    return form


def postback(html: str, target: str, **fields: str) -> dict:
    return form_state(html) | {"__EVENTTARGET": target, "__EVENTARGUMENT": ""} | fields


def team_options(html: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    return [(o["value"], o.get_text(strip=True))
            for o in soup.select(f"select[name='{F_TEAM}'] option") if o.get("value")]


def page_count(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    nums = [int(a.get_text(strip=True)) for a in soup.select(".paging a") if a.get_text(strip=True).isdigit()]
    return max(nums, default=1)


def parse_rows(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.tData01")
    if table is None:
        return []
    headers = [th.get_text(strip=True) for th in table.select("thead th")]
    rows = []
    for tr in table.select("tbody tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.select("td")]
        link = tr.select_one("a[href*='playerId']")
        if len(cells) != len(headers) or link is None:
            continue  # "no data" placeholder rows
        row = dict(zip(headers, cells))
        rows.append({
            "player_id": PLAYER_ID.search(link["href"]).group(1),
            "name_ko": row.pop("선수명"),
            "team_name_ko": row.pop("팀명"),
            **{k: v for k, v in row.items() if k != "순위"},
        })
    return rows


def collect_season(f: Fetcher, kind: str, season: int) -> list[dict]:
    url = BASE + PAGES[kind]
    base = f.get(f"{kind}|base", url)
    season_html = f.get(f"{kind}|{season}", url, postback(base, F_SEASON, **{F_SEASON: str(season), F_SERIES: "0"}))
    out = []
    for code, name in team_options(season_html):
        team_html = f.get(f"{kind}|{season}|{code}|1", url,
                          postback(season_html, F_TEAM, **{F_SEASON: str(season), F_TEAM: code}))
        pages = [team_html]
        for n in range(2, page_count(team_html) + 1):
            pages.append(f.get(f"{kind}|{season}|{code}|{n}", url, postback(team_html, PAGER.format(n))))
        for html in pages:
            for row in parse_rows(html):
                out.append({**row, "team_code": code, "team_name_ko": row["team_name_ko"] or name, "season": season})
    return out


def parse_seasons(spec: str) -> list[int]:
    seasons: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        seasons += list(range(int(a), int(b or a) + 1))
    return seasons


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Collect KBO season records (needs KBO's permission).")
    ap.add_argument("--seasons", default="1982-2026", help="e.g. 1982-2026 or 2024,2026")
    ap.add_argument("--kinds", default="hitter,pitcher")
    ap.add_argument("--refresh", action="store_true", help="ignore the cache (for an in-progress season)")
    ap.add_argument("--delay", type=float, default=DELAY_SECONDS)
    ap.add_argument("--i-have-permission", action="store_true",
                    help="confirm KBO approved automated collection for this project")
    args = ap.parse_args(argv)
    if not args.i_have_permission:
        sys.exit("koreabaseball.com prohibits automated collection without prior approval "
                 "(see robots.txt). Re-run with --i-have-permission only once KBO has approved it.")
    f = Fetcher(delay=args.delay, refresh=args.refresh)
    for kind in args.kinds.split(","):
        for season in parse_seasons(args.seasons):
            rows = collect_season(f, kind, season)
            out = RAW / kind / f"{season}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
            print(f"{kind} {season}: {len(rows)} rows ({f.requests} requests so far)", flush=True)


if __name__ == "__main__":
    main()
