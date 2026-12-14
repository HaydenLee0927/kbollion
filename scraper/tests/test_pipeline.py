"""End-to-end check on synthetic data (made-up players, not real records).

    cd scraper && python3 -m unittest discover tests
"""
from __future__ import annotations

import datetime as dt
import json
import random
import sqlite3
import tempfile
import unittest
from pathlib import Path

from kbollion_data import build_db, collect, make_card
from kbollion_data.export import decode_answers
from kbollion_data.franchises import FRANCHISES

SYL = "가나다라마바사아자차카타파하민준서연지우현수"
FAMILY = "김이박최정강조윤"


def synthetic_records(seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    recs = []
    for i in range(900):
        name = rng.choice(FAMILY) + rng.choice(SYL) + rng.choice(SYL)
        start = rng.randint(1982, 2024)
        clubs = [f for f in FRANCHISES if f.era(start)]
        club = rng.choice(clubs)
        pitcher = i % 2 == 0
        for season in range(start, min(start + rng.randint(1, 15), 2026) + 1):
            if not club.era(season) or rng.random() < 0.1:
                club = rng.choice([f for f in FRANCHISES if f.era(season)])
            base = {"player_id": str(10000 + i), "name_ko": name, "season": season, "team": club.code}
            if pitcher:
                recs.append({**base, "kind": "pitching", "g": rng.randint(5, 60), "w": rng.randint(0, 20),
                             "l": rng.randint(0, 15), "sv": rng.choice([0, 0, 0, 5, 25, 35]), "hld": rng.randint(0, 25),
                             "outs": rng.randint(30, 600), "so": rng.randint(10, 200), "era": rng.uniform(1.5, 7)})
            else:
                pa = rng.randint(20, 650)
                recs.append({**base, "kind": "batting", "g": rng.randint(10, 144), "pa": pa, "ab": int(pa * 0.88),
                             "h": int(pa * rng.uniform(0.15, 0.3)), "hr": rng.choice([0, 3, 8, 15, 22, 31, 42]),
                             "rbi": rng.randint(0, 120), "sb": rng.randint(0, 45), "avg": rng.uniform(0.2, 0.36)})
    return recs


class PipelineTest(unittest.TestCase):
    def test_build_and_make_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            con = build_db.build(synthetic_records(), tmp / "t.sqlite")
            self.assertGreater(con.execute("SELECT COUNT(*) FROM familiarity").fetchone()[0], 800)
            ids_by_day = []
            for day in range(3):
                card = make_card.make_card(con, dt.date(2027, 3, 1 + day), tmp / "web", tmp / "plain")
                self.assertEqual(len(card["prompts"]), 7)
                ids_by_day.append({p["id"] for p in card["prompts"]})
                for p in card["prompts"]:
                    self.assertTrue(p["text"]["ko"] and p["text"]["en"])
                    tiers = {a["tier"] for a in p["answers"]}
                    self.assertIn(1, tiers)
                    self.assertEqual(len({a["names"][0] for a in p["answers"]}), len(p["answers"]))
            self.assertFalse(ids_by_day[0] & ids_by_day[1], "prompts repeated on consecutive days")
            encoded = json.loads((tmp / "web" / "2027-03-01.json").read_text(encoding="utf-8"))
            decoded = decode_answers(encoded["prompts"][0]["payload"])
            self.assertTrue(decoded[0]["names"])
            index = json.loads((tmp / "web" / "index.json").read_text())
            self.assertEqual(index["dates"], ["2027-03-01", "2027-03-02", "2027-03-03"])
            # Same date -> same card.
            again = make_card.make_card(con, dt.date(2027, 3, 1), tmp / "web2", tmp / "plain2")
            self.assertEqual({p["id"] for p in again["prompts"]}, ids_by_day[0])


# Mirrors the markup of koreabaseball.com's record table (checked 2026-12-14).
KBO_HTML = """<html><body><select name="ctl00$ctl00$ctl00$cphContents$cphContents$cphContents$ddlTeam$ddlTeam">
<option value="">팀 선택</option><option value="OB">OB</option><option value="HT">해태</option></select>
<table class="tData01 tt"><thead><tr><th>순위</th><th>선수명</th><th>팀명</th><th>ERA</th><th>G</th><th>W</th>
<th>IP</th><th>SO</th></tr></thead><tbody>
<tr><td>1</td><td><a href="/Record/Player/PitcherDetail/Basic.aspx?playerId=12345">가나다</a></td><td>OB</td>
<td>2.24</td><td>27</td><td>11</td><td>161 1/3</td><td>150</td></tr>
<tr><td colspan="8">데이터가 없습니다.</td></tr></tbody></table>
<div class="paging"><a>1</a><a>2</a><a>3</a></div></body></html>"""


class KboParseTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(collect.team_options(KBO_HTML), [("OB", "OB"), ("HT", "해태")])
        self.assertEqual(collect.page_count(KBO_HTML), 3)
        rows = collect.parse_rows(KBO_HTML)
        self.assertEqual(rows, [{"player_id": "12345", "name_ko": "가나다", "team_name_ko": "OB", "ERA": "2.24",
                                 "G": "27", "W": "11", "IP": "161 1/3", "SO": "150"}])
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / "pitcher").mkdir()
            (raw / "pitcher" / "1995.json").write_text(json.dumps(
                [{**rows[0], "team_code": "OB", "season": 1995}], ensure_ascii=False), encoding="utf-8")
            rec = next(build_db.kbo_raw_records(raw))
            self.assertEqual(rec["outs"], 484)
            self.assertEqual(rec["era"], 2.24)
            self.assertEqual(build_db.franchise_id(rec["team"]), "doosan")

    def test_refuses_without_permission(self):
        with self.assertRaises(SystemExit):
            collect.main([])


if __name__ == "__main__":
    unittest.main()
