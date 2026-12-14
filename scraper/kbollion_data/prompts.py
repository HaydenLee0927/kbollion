"""Turn the SQLite store into candidate trivia prompts, each with the full set of valid answers.

A prompt is {"id", "kind", "text": {"ko", "en"}, "player_ids": [...]}. Ids are stable across runs
so `make_card` can avoid repeating a prompt. Only prompts with MIN..MAX answers are kept: fewer is
a lookup, more makes rarity meaningless.
"""
from __future__ import annotations

import sqlite3
from itertools import combinations

from .franchises import BY_ID, FRANCHISES, Franchise

MIN_ANSWERS = 8
MAX_ANSWERS = 150
DECADES = (1980, 1990, 2000, 2010, 2020)
RECENT = 2010  # "since 2010" prompts


def franchise_label(f: Franchise) -> dict:
    """'KIA 타이거즈(해태 포함)' / 'KIA Tigers (incl. Haitai)'."""
    prior = [e for e in f.eras[:-1]]
    if not prior:
        return {"ko": f.current.ko, "en": f.current.en}
    ko = "·".join(dict.fromkeys(e.short_ko for e in prior))
    en = ", ".join(dict.fromkeys(e.short_en for e in prior))
    return {"ko": f"{f.current.ko}({ko} 포함)", "en": f"{f.current.en} (incl. {en})"}


def with_gwa(word: str) -> str:
    """Attach 와/과 by the last Hangul syllable's final consonant (digits/latin read as Korean)."""
    for ch in reversed(word):
        if 0xAC00 <= ord(ch) <= 0xD7A3:
            return word + ("과" if (ord(ch) - 0xAC00) % 28 else "와")
        if ch.isalnum():
            # Letters/digits as read aloud: G(지)->와, L(엘)/M(엠)/N(엔)/R(알)/0(영)/1(일)/3(삼)/6(육)/7(칠)/8(팔)->과
            return word + ("과" if ch.upper() in "LMNR013678" else "와")
    return word + "와(과)"


def decade_label(d: int) -> dict:
    return {"ko": f"{d}년대", "en": f"the {d}s"}


# (id, table, condition SQL, ko phrase, en phrase)
SEASON_FEATS = (
    ("hr40", "batting_season", "hr >= 40", "한 시즌 40홈런 이상을 친", "hit 40+ home runs in a season"),
    ("hr30", "batting_season", "hr >= 30", "한 시즌 30홈런 이상을 친", "hit 30+ home runs in a season"),
    ("hr20", "batting_season", "hr >= 20", "한 시즌 20홈런 이상을 친", "hit 20+ home runs in a season"),
    ("h170", "batting_season", "h >= 170", "한 시즌 170안타 이상을 친", "had 170+ hits in a season"),
    ("h150", "batting_season", "h >= 150", "한 시즌 150안타 이상을 친", "had 150+ hits in a season"),
    ("rbi100", "batting_season", "rbi >= 100", "한 시즌 100타점 이상을 올린", "drove in 100+ runs in a season"),
    ("avg330", "batting_season", "avg >= 0.330 AND pa >= 400", "한 시즌 타율 0.330 이상(400타석 이상)을 기록한",
     "hit .330+ in a season (400+ PA)"),
    ("sb40", "batting_season", "sb >= 40", "한 시즌 40도루 이상을 기록한", "stole 40+ bases in a season"),
    ("w15", "pitching_season", "w >= 15", "한 시즌 15승 이상을 거둔", "won 15+ games in a season"),
    ("w10", "pitching_season", "w >= 10", "한 시즌 10승 이상을 거둔", "won 10+ games in a season"),
    ("sv30", "pitching_season", "sv >= 30", "한 시즌 30세이브 이상을 기록한", "saved 30+ games in a season"),
    ("sv20", "pitching_season", "sv >= 20", "한 시즌 20세이브 이상을 기록한", "saved 20+ games in a season"),
    ("hld20", "pitching_season", "hld >= 20", "한 시즌 20홀드 이상을 기록한", "recorded 20+ holds in a season"),
    ("so150", "pitching_season", "so >= 150", "한 시즌 150탈삼진 이상을 기록한", "struck out 150+ in a season"),
    ("era2", "pitching_season", "era < 2.5 AND outs >= 432", "한 시즌 평균자책점 2.50 미만(144이닝 이상)을 기록한",
     "posted a sub-2.50 ERA in a season (144+ IP)"),
)

CAREER_FEATS = (
    ("chr200", "batting_season", "SUM(hr) >= 200", "통산 200홈런 이상을 친", "hit 200+ career home runs"),
    ("chr100", "batting_season", "SUM(hr) >= 100", "통산 100홈런 이상을 친", "hit 100+ career home runs"),
    ("ch1500", "batting_season", "SUM(h) >= 1500", "통산 1500안타 이상을 친", "had 1,500+ career hits"),
    ("cw100", "pitching_season", "SUM(w) >= 100", "통산 100승 이상을 거둔", "won 100+ career games"),
    ("csv100", "pitching_season", "SUM(sv) >= 100", "통산 100세이브 이상을 기록한", "saved 100+ career games"),
)


def full_coverage_from(con: sqlite3.Connection) -> int | None:
    """First season from which every later season has a full roster (200+ batting lines), as the
    Daum or KBO sources give; earlier seasons come only from Wikipedia articles of notable players."""
    seasons = dict(con.execute("SELECT season, COUNT(*) FROM batting_season GROUP BY season"))
    if not seasons:
        return None
    first = None
    for season in range(max(seasons), min(seasons) - 1, -1):
        if seasons.get(season, 0) < 200:
            break
        first = season
    return first


def _ids(con: sqlite3.Connection, sql: str, args: tuple = ()) -> list[str]:
    return [r[0] for r in con.execute(sql, args)]


def generate(con: sqlite3.Connection) -> list[dict]:
    out: list[dict] = []

    first_full = full_coverage_from(con)

    def add(pid: str, kind: str, ko: str, en: str, ids: list[str], since: int = 0) -> None:
        """since = first season the prompt covers; answers are complete only if every season from
        there on has full rosters in the store."""
        ids = sorted(set(ids))
        if MIN_ANSWERS <= len(ids) <= MAX_ANSWERS:
            out.append({"id": pid, "kind": kind, "text": {"ko": ko, "en": en}, "player_ids": ids,
                        "complete": first_full is not None and since >= first_full})

    for key, table, cond, ko, en in SEASON_FEATS:
        # League-wide, all time.
        add(f"{key}-all", f"season-{key}", f"KBO에서 {ko} 선수를 대세요", f"Name a KBO player who {en}",
            _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond}"))
        for d in DECADES:
            lab = decade_label(d)
            add(f"{key}-{d}s", f"season-{key}", f"{lab['ko']}에 {ko} 선수를 대세요",
                f"Name a player who {en} in {lab['en']}",
                _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond} AND season BETWEEN ? AND ?",
                     (d, d + 9)), since=d)
        for f in FRANCHISES:
            lab = franchise_label(f)
            add(f"{key}-{f.id}", f"season-{key}", f"{lab['ko']} 소속으로 {ko} 선수를 대세요",
                f"Name a player who {en} for the {lab['en']}",
                _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond} AND franchise_id = ?", (f.id,)))
            # Same, limited to the seasons with full rosters (so the answer list is complete).
            add(f"{key}-{f.id}-since{RECENT}", f"season-{key}",
                f"{RECENT}년 이후 {lab['ko']} 소속으로 {ko} 선수를 대세요",
                f"Name a player who {en} for the {lab['en']} since {RECENT}",
                _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond} AND franchise_id = ? AND season >= ?",
                     (f.id, RECENT)), since=RECENT)
        add(f"{key}-since{RECENT}", f"season-{key}", f"{RECENT}년 이후 KBO에서 {ko} 선수를 대세요",
            f"Name a player who {en} since {RECENT}",
            _ids(con, f"SELECT DISTINCT player_id FROM {table} WHERE {cond} AND season >= ?", (RECENT,)), since=RECENT)

    for key, table, cond, ko, en in CAREER_FEATS:
        add(f"{key}-all", f"career-{key}", f"KBO 통산 기록: {ko} 선수를 대세요", f"Name a KBO player who {en}",
            _ids(con, f"SELECT player_id FROM {table} GROUP BY player_id HAVING {cond}"))
        for f in FRANCHISES:
            lab = franchise_label(f)
            add(f"{key}-{f.id}", f"career-{key}", f"{lab['ko']}에서만 따져 {ko} 선수를 대세요",
                f"Name a player who {en} with the {lab['en']} alone",
                _ids(con, f"SELECT player_id FROM {table} WHERE franchise_id = ? GROUP BY player_id HAVING {cond}",
                     (f.id,)))

    # Played for both clubs (at least 10 games for each, where games are known).
    stints: dict[str, set[str]] = {}
    for pid, fid in con.execute("SELECT player_id, franchise_id FROM played_for WHERE g >= 10"):
        stints.setdefault(fid, set()).add(pid)
    for a, b in combinations(sorted(stints), 2):
        fa, fb = franchise_label(BY_ID[a]), franchise_label(BY_ID[b])
        add(f"both-{a}-{b}", "both", f"{with_gwa(fa['ko'])} {fb['ko']}에서 모두 뛴 선수를 대세요",
            f"Name a player who played for both the {fa['en']} and the {fb['en']}", list(stints[a] & stints[b]))

    # Regulars of a club in a decade (100+ games in a season, or 20+ pitching appearances).
    for f in FRANCHISES:
        for d in DECADES:
            era = f.era(d + 5) or f.era(d)
            if era is None:
                continue
            lab = decade_label(d)
            ids = _ids(con, """
                SELECT player_id FROM batting_season WHERE franchise_id = ? AND season BETWEEN ? AND ? AND g >= 100
                UNION SELECT player_id FROM pitching_season WHERE franchise_id = ? AND season BETWEEN ? AND ?
                AND g >= 30""", (f.id, d, d + 9, f.id, d, d + 9))
            add(f"regular-{f.id}-{d}s", "regular",
                f"{lab['ko']} {era.ko}의 주전 선수를 대세요 (한 시즌 100경기 출전 또는 30경기 등판)",
                f"Name a {era.en} regular from {lab['en']} (100+ games or 30+ pitching appearances in a season)",
                ids, since=d)
    out += award_prompts(con)
    out += fact_prompts(con, stints)
    return out


AWARDS = {
    "MVP": ("MVP", "MVP"), "ROY": ("신인상", "Rookie of the Year"), "AVG": ("타격왕(타율 1위)", "batting title"),
    "HR": ("홈런왕", "home run title"), "RBI": ("타점왕", "RBI title"), "R": ("득점왕", "runs title"),
    "SB": ("도루왕", "stolen base title"), "ERA": ("평균자책점 1위", "ERA title"),
    "SO": ("탈삼진왕", "strikeout title"), "SV": ("세이브왕", "saves title"), "HLD": ("홀드왕", "holds title"),
}
GG_POS = {"P": ("투수", "pitcher"), "C": ("포수", "catcher"), "1B": ("1루수", "first baseman"),
          "2B": ("2루수", "second baseman"), "3B": ("3루수", "third baseman"), "SS": ("유격수", "shortstop"),
          "OF": ("외야수", "outfielder"), "DH": ("지명타자", "designated hitter")}
BATTING_TITLES = ("AVG", "HR", "RBI", "R", "SB")
PITCHING_TITLES = ("ERA", "SO", "SV", "HLD")


def award_prompts(con: sqlite3.Connection) -> list[dict]:
    out: list[dict] = []

    def add(pid, kind, ko, en, ids):
        ids = sorted(set(ids))
        if MIN_ANSWERS <= len(ids) <= MAX_ANSWERS:
            out.append({"id": pid, "kind": kind, "text": {"ko": ko, "en": en}, "player_ids": ids})

    def winners(awards, extra="", args=()):
        marks = ",".join("?" * len(awards))
        return _ids(con, f"SELECT DISTINCT player_id FROM award WHERE award IN ({marks}) {extra}",
                    (*awards, *args))

    for code, (ko, en) in AWARDS.items():
        add(f"award-{code}", "award", f"KBO {ko} 수상 경력이 있는 선수를 대세요",
            f"Name a player who won a KBO {en}", winners([code]))
    for code, (ko, en) in GG_POS.items():
        add(f"gg-{code}", "golden-glove", f"{ko} 부문 골든글러브를 받은 선수를 대세요",
            f"Name a Golden Glove winner at {en}", winners([f"GG_{code}"]))
    gg_all = [f"GG_{c}" for c in GG_POS]
    for d in DECADES:
        lab = decade_label(d)
        add(f"gg-{d}s", "golden-glove", f"{lab['ko']}에 골든글러브를 받은 선수를 대세요",
            f"Name a Golden Glove winner from {lab['en']}", winners(gg_all, "AND season BETWEEN ? AND ?", (d, d + 9)))
        add(f"titles-bat-{d}s", "titles", f"{lab['ko']}에 타격 타이틀(타율·홈런·타점·득점·도루 1위)을 차지한 선수를 대세요",
            f"Name a player who won a batting title (AVG, HR, RBI, R, SB) in {lab['en']}",
            winners(BATTING_TITLES, "AND season BETWEEN ? AND ?", (d, d + 9)))
    for f in FRANCHISES:
        lab = franchise_label(f)
        add(f"gg-{f.id}", "golden-glove", f"{lab['ko']} 소속으로 골든글러브를 받은 선수를 대세요",
            f"Name a Golden Glove winner with the {lab['en']}", winners(gg_all, "AND franchise_id = ?", (f.id,)))
        add(f"titles-bat-{f.id}", "titles",
            f"{lab['ko']} 소속으로 타격 타이틀(타율·홈런·타점·득점·도루 1위)을 차지한 선수를 대세요",
            f"Name a player who won a batting title (AVG, HR, RBI, R, SB) with the {lab['en']}",
            winners(BATTING_TITLES, "AND franchise_id = ?", (f.id,)))
        add(f"titles-pit-{f.id}", "titles",
            f"{lab['ko']} 소속으로 투수 타이틀(평균자책점·탈삼진·세이브·홀드 1위)을 차지한 선수를 대세요",
            f"Name a pitcher who won a pitching title (ERA, SO, SV, HLD) with the {lab['en']}",
            winners(PITCHING_TITLES, "AND franchise_id = ?", (f.id,)))
    return out


POSITIONS = {"catcher": ("포수", "catcher"), "infield": ("내야수", "infielder"), "outfield": ("외야수", "outfielder"),
             "pitcher": ("투수", "pitcher")}
LEAGUE_NAMES = {"mlb": ("메이저리그(MLB)", "MLB"), "npb": ("일본 프로야구(NPB)", "NPB")}


def fact_prompts(con: sqlite3.Connection, stints: dict[str, set[str]]) -> list[dict]:
    out: list[dict] = []

    def add(pid, kind, ko, en, ids):
        ids = sorted(set(ids))
        if MIN_ANSWERS <= len(ids) <= MAX_ANSWERS:
            out.append({"id": pid, "kind": kind, "text": {"ko": ko, "en": en}, "player_ids": ids})

    def having(kind: str, value: str) -> set[str]:
        return set(_ids(con, "SELECT player_id FROM player_attr WHERE kind = ? AND value = ?", (kind, value)))

    foreign = set(_ids(con, "SELECT id FROM player WHERE is_foreign = 1"))
    for f in FRANCHISES:
        lab, members = franchise_label(f), stints.get(f.id, set())
        add(f"foreign-{f.id}", "foreign", f"{lab['ko']}에서 뛴 외국인 선수를 대세요",
            f"Name a foreign player who played for the {lab['en']}", members & foreign)
        for pos, (ko, en) in POSITIONS.items():
            if pos == "pitcher":
                continue
            add(f"pos-{pos}-{f.id}", "position", f"{lab['ko']}에서 뛴 {ko}를 대세요",
                f"Name a {en} who played for the {lab['en']}", members & having("position", pos))
        for lg, (ko, en) in LEAGUE_NAMES.items():
            add(f"{lg}-{f.id}", "league", f"{ko}에서도 뛴 {lab['ko']} 출신 선수를 대세요",
                f"Name a {lab['en']} player who also played in {en}", members & having("league", lg))
    for lg, (ko, en) in LEAGUE_NAMES.items():
        add(f"{lg}-korean", "league", f"{ko}에서도 뛴 한국인 KBO 선수를 대세요",
            f"Name a Korean KBO player who also played in {en}", having("league", lg) - foreign)
    for kind, label_ko, label_en in (("school", "출신", "alumni"), ("birthplace", "태생", "natives")):
        for (value,) in con.execute("SELECT DISTINCT value FROM player_attr WHERE kind = ?", (kind,)):
            ids = having(kind, value)
            if kind == "school" and not value.endswith(("고등학교", "대학교")):
                continue  # elementary/middle schools are too obscure to be fun
            if kind == "school":
                add(f"school-{value}", "school", f"{value} 출신 KBO 선수를 대세요",
                    f"Name a KBO player who attended {value}", ids)
            else:
                add(f"born-{value}", "birthplace", f"{value}에서 태어난 KBO 선수를 대세요",
                    f"Name a KBO player born in {value}", ids)
    return out
