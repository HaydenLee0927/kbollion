"""Offline checks for the Wikipedia table parsing in kbollion_data.wiki."""
import unittest

from bs4 import BeautifulSoup

from kbollion_data import wiki

TABLE = """<table class="wikitable"><tr><th>연도</th><th>이름</th><th>소속</th></tr>
<tr><td>1983년</td><td rowspan="2"><a rel="mw:WikiLink" href="./가나다_(야구_선수)">가나다</a></td>
<td rowspan="2"><a rel="mw:WikiLink" href="./삼성_라이온즈">삼성 라이온즈</a></td></tr>
<tr><td>1984년</td></tr>
<tr><td>1985년</td><td>라마바 · 사아자</td><td>해태 타이거즈</td></tr></table>"""


class WikiParseTest(unittest.TestCase):
    def test_grid_expands_rowspan(self):
        g = wiki.grid(BeautifulSoup(TABLE, "html.parser").table)
        self.assertEqual([c.get_text(strip=True) for c in g[2]], ["1984년", "가나다", "삼성 라이온즈"])
        self.assertEqual(wiki._links(g[2][1]), ["가나다 (야구 선수)"])
        self.assertEqual(wiki._names(g[3][1]), ["라마바", "사아자"])

    def test_team_names(self):
        for text, fid in [("OB", "doosan"), ("해태 타이거즈", "kia"), ("kt", "kt"), ("SK", "ssg"),
                          ("넥센", "kiwoom"), ("태평양", "hyundai"), ("MBC 청룡", "lg"), ("SSG [ 13 ]", "ssg"), ("우리·히어로즈", "kiwoom")]:
            self.assertEqual(wiki.team_id(text), fid, text)

    def test_foreign_clubs_dont_match_nicknames(self):
        for text in ("요미우리 자이언츠", "주니치", "세이부 라이온즈", "한신 타이거스"):
            self.assertIsNone(wiki.team_id(text), text)

    def test_clean_label(self):
        self.assertEqual(wiki.clean_label("김성한 (야구 선수)"), "김성한")


if __name__ == "__main__":
    unittest.main()
