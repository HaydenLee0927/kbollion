"""Romanize Korean player names so English-mode players can type them.

KBO names are usually written family-name-first with the given name hyphenated ("Lee Dae-ho"),
using traditional surname spellings (Lee, Park, Choi) rather than Revised Romanization (I, Bak, Choe).
We emit a few spellings as answer aliases; fuzzy matching in the web app covers small differences.
"""
from __future__ import annotations

CHO = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
JUNG = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi",
        "yu", "eu", "ui", "i"]
JONG = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t", "t",
        "ng", "t", "t", "k", "t", "p", "t"]

# Common surname spellings, most common first (the first is used for display).
SURNAMES: dict[str, list[str]] = {
    "김": ["Kim", "Gim"], "이": ["Lee", "Yi", "Rhee", "I"], "박": ["Park", "Pak", "Bak"],
    "최": ["Choi", "Choe"], "정": ["Jung", "Jeong", "Chung"], "강": ["Kang", "Gang"], "조": ["Cho", "Jo"],
    "윤": ["Yoon", "Yun"], "장": ["Jang", "Chang"], "임": ["Lim", "Im", "Yim"], "한": ["Han"],
    "오": ["Oh", "O"], "서": ["Seo", "Suh"], "신": ["Shin", "Sin"], "권": ["Kwon", "Gwon"],
    "황": ["Hwang"], "안": ["Ahn", "An"], "송": ["Song"], "류": ["Ryu", "Yoo", "Ryoo"], "유": ["Yoo", "Yu"],
    "전": ["Jeon", "Jun", "Chun"], "홍": ["Hong"], "고": ["Ko", "Go"], "문": ["Moon", "Mun"],
    "양": ["Yang"], "손": ["Son", "Sohn"], "배": ["Bae"], "백": ["Baek", "Paik"], "허": ["Heo", "Huh"],
    "노": ["Noh", "No", "Roh"], "남": ["Nam"], "심": ["Shim", "Sim"], "하": ["Ha"], "곽": ["Kwak", "Gwak"],
    "성": ["Sung", "Seong"], "차": ["Cha"], "주": ["Joo", "Ju"], "우": ["Woo", "U"], "구": ["Koo", "Gu", "Ku"],
    "나": ["Na", "Ra"], "민": ["Min"], "진": ["Jin"], "지": ["Ji"], "엄": ["Eom", "Um"], "채": ["Chae"],
    "원": ["Won"], "천": ["Cheon", "Chun"], "방": ["Bang"], "공": ["Kong", "Gong"], "현": ["Hyun", "Hyeon"],
    "함": ["Ham"], "변": ["Byun", "Byeon"], "염": ["Yeom"], "여": ["Yeo"], "추": ["Choo", "Chu"],
    "도": ["Do"], "소": ["So"], "석": ["Seok", "Suk"], "선": ["Sun", "Seon"], "설": ["Seol"],
    "마": ["Ma"], "길": ["Gil", "Kil"], "연": ["Yeon"], "위": ["Wi"], "표": ["Pyo"], "명": ["Myung"],
    "기": ["Ki", "Gi"], "반": ["Ban"], "왕": ["Wang"], "금": ["Keum", "Geum"], "옥": ["Ok"], "육": ["Yook"],
    "인": ["In"], "맹": ["Maeng"], "제": ["Je"], "모": ["Mo"], "탁": ["Tak"], "국": ["Kook", "Guk"],
    "어": ["Eo"], "은": ["Eun"], "편": ["Pyun"], "용": ["Yong"], "예": ["Ye"], "봉": ["Bong"], "경": ["Kyung"],
}
COMPOUND_SURNAMES = {"남궁": ["Namgung"], "황보": ["Hwangbo"], "선우": ["Sunwoo", "Seonu"], "제갈": ["Jegal"],
                     "독고": ["Dokgo"], "사공": ["Sagong"]}


def _syllable(ch: str) -> str:
    code = ord(ch) - 0xAC00
    if not 0 <= code <= 11171:
        return ch
    return CHO[code // 588] + JUNG[(code % 588) // 28] + JONG[code % 28]


# Popular (pre-2000 / McCune-Reischauer-ish) spellings that players actually use: Hyun-jin, Shin-soo.
POPULAR = {"hyeon": "hyun", "sin": "shin", "su": "soo", "seok": "suk", "yeong": "young", "jeong": "jung",
           "yeon": "yun", "seon": "sun", "eon": "un", "gyu": "kyu", "gyeong": "kyung", "geun": "keun",
           "gwang": "kwang", "gi": "ki", "gu": "koo", "ju": "joo", "u": "woo", "deok": "duk", "beom": "bum",
           "si": "shi", "ui": "eui", "jun": "joon", "yun": "yoon", "hun": "hoon", "jin": "jin"}


def romanize_given(given: str, popular: bool = False) -> str:
    """Per-syllable romanization joined with hyphens, as KBO rosters write given names."""
    parts = [_syllable(c) for c in given if not c.isspace()]
    if popular:
        parts = [POPULAR.get(p, p) for p in parts]
    return "-".join(parts).capitalize() if parts else ""


def is_hangul_name(name: str) -> bool:
    return bool(name) and all(0xAC00 <= ord(c) <= 0xD7A3 for c in name)


def split_name(name_ko: str) -> tuple[str, str] | None:
    if not is_hangul_name(name_ko) or not 2 <= len(name_ko) <= 4:
        return None
    if len(name_ko) >= 3 and name_ko[:2] in COMPOUND_SURNAMES:
        return name_ko[:2], name_ko[2:]
    if name_ko[0] in SURNAMES:
        return name_ko[0], name_ko[1:]
    return None  # most likely a foreign player's transliterated name


def romanizations(name_ko: str) -> list[str]:
    """Accepted English spellings of a Korean name. The first is the display form ('Lee Dae-ho').

    Foreign players' Hangul names are transliterations of their real names, which this can't
    recover; those need name_en from the source.
    """
    parts = split_name(name_ko)
    if parts is None:
        return []
    family, given = parts
    fams = COMPOUND_SURNAMES.get(family) or SURNAMES[family]
    out = []
    for g in dict.fromkeys([romanize_given(given, popular=True), romanize_given(given)]):
        for f in fams:
            out += [f"{f} {g}", f"{g} {f}", f"{f} {g.replace('-', '')}"]
    return list(dict.fromkeys(out))
