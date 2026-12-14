"""Polite, cached fetcher for koreabaseball.com record pages.

Run this on your own machine: the cloud dev session cannot reach koreabaseball.com.
The record pages are ASP.NET WebForms; season/team filters are postbacks that need the
page's __VIEWSTATE fields, which `postback` carries over.

NOTE: the page URLs and form field names below are a starting point and have not been
verified against the live site yet. Check them in your browser's dev tools before a full run.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://www.koreabaseball.com"
PAGES = {
    "hitter": "/Record/Player/HitterBasic/Basic1.aspx",
    "pitcher": "/Record/Player/PitcherBasic/Basic1.aspx",
}
CACHE = Path(__file__).resolve().parents[1] / ".cache"
DELAY_SECONDS = 2.0
HEADERS = {"User-Agent": "kbollion-data/0.1 (personal non-commercial project)"}

_last_request = 0.0
session = requests.Session()
session.headers.update(HEADERS)


def _throttle() -> None:
    global _last_request
    wait = DELAY_SECONDS - (time.monotonic() - _last_request)
    if wait > 0:
        time.sleep(wait)
    _last_request = time.monotonic()


def _cache_path(key: str) -> Path:
    return CACHE / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".html")


def fetch(path: str, form: dict | None = None) -> str:
    """GET (or POST with form) a page, caching the HTML on disk so each page is fetched once."""
    key = path + "|" + repr(sorted((form or {}).items()))
    cached = _cache_path(key)
    if cached.exists():
        return cached.read_text(encoding="utf-8")
    _throttle()
    url = BASE + path
    resp = session.post(url, data=form, timeout=30) if form else session.get(url, timeout=30)
    resp.raise_for_status()
    CACHE.mkdir(exist_ok=True)
    cached.write_text(resp.text, encoding="utf-8")
    return resp.text


def hidden_fields(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    return {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden][name]")}


def postback(path: str, html: str, target: str, extra: dict) -> str:
    form = hidden_fields(html) | {"__EVENTTARGET": target, "__EVENTARGUMENT": ""} | extra
    return fetch(path, form)


def parse_table(html: str) -> list[dict]:
    """Parse the first stats table on a page into a list of {header: cell} rows."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.tData01, table")
    if table is None:
        return []
    headers = [th.get_text(strip=True) for th in table.select("thead th")]
    rows = []
    for tr in table.select("tbody tr"):
        cells = [td.get_text(strip=True) for td in tr.select("td")]
        if headers and len(cells) == len(headers):
            row = dict(zip(headers, cells))
            link = tr.select_one("a[href*='playerId']")
            if link:
                row["_href"] = link["href"]
            rows.append(row)
    return rows
