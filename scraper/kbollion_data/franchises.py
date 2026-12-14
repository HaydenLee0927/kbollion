"""KBO franchise lineage: every historical name, so 'Haitai' counts for KIA and 'OB' for Doosan.

Team codes are the ones koreabaseball.com uses in its record filters (verified 2026-12-14).
A franchise keeps one code across renames (OB -> Doosan, HT -> Haitai/KIA, SK -> SK/SSG, ...).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Era:
    first: int
    last: int | None  # None = current
    ko: str
    en: str
    short_ko: str
    short_en: str


@dataclass(frozen=True)
class Franchise:
    id: str
    code: str  # koreabaseball.com team code
    eras: tuple[Era, ...]
    nicknames: tuple[str, ...] = ()

    @property
    def active(self) -> bool:
        return self.eras[-1].last is None

    @property
    def current(self) -> Era:
        return self.eras[-1]

    def era(self, season: int) -> Era | None:
        for e in self.eras:
            if e.first <= season and (e.last is None or season <= e.last):
                return e
        return None

    def names(self) -> list[str]:
        """Every accepted spelling across eras, for answer matching."""
        out: list[str] = []
        for e in self.eras:
            out += [e.ko, e.en, e.short_ko, e.short_en]
        out += list(self.nicknames)
        return list(dict.fromkeys(n for n in out if n))


FRANCHISES: tuple[Franchise, ...] = (
    Franchise("samsung", "SS", (Era(1982, None, "삼성 라이온즈", "Samsung Lions", "삼성", "Samsung"),), ("라이온즈",)),
    Franchise("lotte", "LT", (Era(1982, None, "롯데 자이언츠", "Lotte Giants", "롯데", "Lotte"),), ("자이언츠",)),
    Franchise(
        "kia", "HT",
        (
            Era(1982, 2000, "해태 타이거즈", "Haitai Tigers", "해태", "Haitai"),
            Era(2001, None, "KIA 타이거즈", "KIA Tigers", "KIA", "KIA"),
        ),
        ("기아", "기아 타이거즈", "타이거즈"),
    ),
    Franchise(
        "lg", "LG",
        (
            Era(1982, 1989, "MBC 청룡", "MBC Blue Dragons", "MBC", "MBC"),
            Era(1990, None, "LG 트윈스", "LG Twins", "LG", "LG"),
        ),
        ("엘지", "트윈스"),
    ),
    Franchise(
        "doosan", "OB",
        (
            Era(1982, 1998, "OB 베어스", "OB Bears", "OB", "OB"),
            Era(1999, None, "두산 베어스", "Doosan Bears", "두산", "Doosan"),
        ),
        ("베어스",),
    ),
    Franchise(
        "hanwha", "HH",
        (
            Era(1986, 1993, "빙그레 이글스", "Binggrae Eagles", "빙그레", "Binggrae"),
            Era(1994, None, "한화 이글스", "Hanwha Eagles", "한화", "Hanwha"),
        ),
        ("이글스",),
    ),
    Franchise(
        "ssg", "SK",
        (
            Era(2000, 2020, "SK 와이번스", "SK Wyverns", "SK", "SK"),
            Era(2021, None, "SSG 랜더스", "SSG Landers", "SSG", "SSG"),
        ),
        ("와이번스", "랜더스"),
    ),
    Franchise(
        "kiwoom", "WO",
        (
            Era(2008, 2008, "우리 히어로즈", "Woori Heroes", "우리", "Woori"),
            Era(2009, 2009, "히어로즈", "Heroes", "히어로즈", "Heroes"),
            Era(2010, 2018, "넥센 히어로즈", "Nexen Heroes", "넥센", "Nexen"),
            Era(2019, None, "키움 히어로즈", "Kiwoom Heroes", "키움", "Kiwoom"),
        ),
    ),
    Franchise("nc", "NC", (Era(2013, None, "NC 다이노스", "NC Dinos", "NC", "NC"),), ("엔씨", "다이노스")),
    Franchise("kt", "KT", (Era(2015, None, "KT 위즈", "KT Wiz", "KT", "KT"),), ("케이티", "위즈")),
    # Defunct franchises.
    Franchise(
        "hyundai", "HD",
        (
            Era(1982, 1985, "삼미 슈퍼스타즈", "Sammi Superstars", "삼미", "Sammi"),
            Era(1985, 1987, "청보 핀토스", "Chungbo Pintos", "청보", "Chungbo"),
            Era(1988, 1995, "태평양 돌핀스", "Pacific Dolphins", "태평양", "Pacific"),
            Era(1996, 2007, "현대 유니콘스", "Hyundai Unicorns", "현대", "Hyundai"),
        ),
    ),
    Franchise("ssangbangwool", "SB", (Era(1991, 1999, "쌍방울 레이더스", "Ssangbangwool Raiders", "쌍방울", "Ssangbangwool"),)),
)

BY_ID = {f.id: f for f in FRANCHISES}
BY_CODE = {f.code: f for f in FRANCHISES}


def franchise_for_code(code: str) -> Franchise:
    try:
        return BY_CODE[code]
    except KeyError:
        raise KeyError(f"unknown KBO team code {code!r}: add it to franchises.py") from None
