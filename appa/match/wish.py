"""What someone says they want, in their own words: "ML engineer at a small company in Chicago, remote is fine, no
sales" is one kind of job, one thing to leave out, and things the filters are for.

It goes by rules, and only cuts what it is sure of: a word too many in a wish does little, and a job word lost or taken
for something unwanted does harm. What could be meant either way counts as neither.
"""

from __future__ import annotations

import re
from functools import lru_cache

from appa.match import words
from appa.tags import world
from appa.tags.place import STATE_BY_NAME, STATES

MOST = 5  # "data analyst, business analyst" is two

# "it" is the trade ("it support") unless it is the pronoun ("I enjoy it", "it has to be remote").
_IT = (
    r"(?<!\bdo )(?<!\bmake )(?<!\blike )(?<!\blove )(?<!\benjoy )\bit\b"
    r"(?!['\u2019]|\s+(?:is|has|was|can|will|would|should|could|must|needs|pays|to|be)\b)"
)
_AMOUNT = re.compile(
    r"(?:\$\s?\d[\d,.]*\s?k?\b|\b(?!401k)\d[\d,.]*k\b|\b\d{2,3},\d{3}\b|\b\d+(?=\s*(?:/|an?\b|per\b)\s*h(?:ou)?r))\+?"
    r"(?:\s*(?:/|\ban?\b|\bper\b)\s*(?:hour|hr|year|yr|month|week)\b)?",
    re.I,
)
# How, when and where one works, in more than one word. (Single words are in _ASIDE.)
_WAY = re.compile(
    r"\b(?:work(?:ing)?\s+)?(?:from|(?:close|near)(?:\s+to)?)\s+home\b|\bin-(?:office|person)\b|\bin\s+person\b"
    r"|\bin\s+(?:an?\s+|the\s+)?office(?=\s*(?:$|[,;.]|or\b|and\b))|\bon[\s-]?site\b|\b(?:full|part)[\s-]?time\b"
    r"|\bcareer\s+in\b",
    re.I,
)
# A "no" about the person, or about how sure they are, says nothing about the kind of job.
_ABOUT_ME = re.compile(
    r"\b(?:no|without|with\s+no|(?:do|ca|wo)n['\u2019]?t(?:\s+(?:have|need|want\s+to))?|(?:not|un)\s*(?:able|willing)\s+to)"
    r"\s+(?:(?:any|an?|much|prior|previous|work|college|visa)\s+)*(?:experience|degree|diploma|licen[sc]e|certifi\w+|car"
    r"|relocat\w*|commut\w*|visa|sponsorship)\b(?:\s+(?:is\s+)?(?:needed|required|necessary))?"
    r"(?:\s+(?:in|with|as)\b[^,;.]*)?"
    r"|\b(?:(?:do|would)n['\u2019]?t|not)\s+(?:really\s+)?(?:mind|care)\b[^,;.]*|\bif\s+not\b,?(?:\s+then\b)?"
    r"|\b(?:no|not)\s+(?:sure|picky|preference|matter|problem|idea|rush)\b[^,;.]*"
    r"|\bnon[\s-](?!profit)\w+",
    re.I,
)
_BUT = re.compile(r"\b(?:anything|everything|any\s+\w+)\s+but\b", re.I)  # "anything but sales"
_SENTENCE = re.compile(r"[;\n|]|(?<=\w{3})[.!?](?=\s|$)|\bbut\b", re.I)
_NOT = re.compile(
    r"\b(?:no|not|never|nor|neither|none|nothing|without|except(?:\s+for)?|excluding|avoid(?:ing)?|hates?|dislikes?"
    r"|(?:other|rather)\s+than|instead\s+of|(?:do|does|did|is|are|was|would|should|wo|ca)n['\u2019]?t)\b"
    r"(?!\s+(?:only|just|necessarily|limited)\b)",
    re.I,
)
_LIST = re.compile(r"\s+(?:or|and|nor)\s+|^\s*(?:or|and|nor)\s+", re.I)
_LEVEL = re.compile(
    r"(?:(?:entry|junior)[\s-]level|junior|jr\.?|new\s+(?:college\s+)?grad\w*|recent\s+grad\w*|graduate|early\s+career"
    r"|intern(?:ship)?s?)(?:\s+(?:jobs?|roles?|positions?|level))*",
    re.I,
)

# Words about the wish or the employer, not the work. Pay, place, workplace, hours and visas have filters.
_ASIDE = frozenset(
    "just only want wants wanting like love enjoy prefer preferred preferably ideally looking look find seeking "
    "interested please maybe perhaps really mostly mainly something anything everything someone kind type sort open "
    "willing okay ok fine cool nice fun mind related involve involves role roles position positions companies "
    "employer opportunity opportunities hours pay pays paying salary least minimum remote remotely hybrid onsite wfh "
    "flexible anywhere location relocate relocation based near close small big large startup startups start-up need "
    "needed require required degree visa visas sponsor sponsors sponsorship h1b h-1b starting asap soon usa has have "
    "had get am d m ll ve re don doesn didn isn aren won".split()
)
# Common words that are part of what a job is called when they stand beside another: "social work", "full stack".
_BESIDE = frozenset("company day days experience full new skills team teams time week work year years".split())
# When someone works says nothing about the kind of job, and refusing it isn't the start of a list of unwanted jobs.
_HOURS = frozenset(
    "1st 2nd 3rd first second third day days evening evenings holiday holidays morning mornings night nights overnight "
    "overnights overtime schedule shift shifts weekday weekdays weekend weekends".split()
)
_TERMS = _HOURS | {"driving", "lifting", "travel"}
# Letters that are a state and also work (a PA, an MA, CT scans, the OR): a state only right after a town.
_WORK_TOO = frozenset({"AR", "CT", "DE", "MA", "MD", "MT", "OR", "PA", "PR", "VA"})
_NOT_TOWNS = frozenset(
    {"baker", "college", "corona", "cypress", "grants", "mason", "media", "post", "providence", "talent"}
)
_AREAS = (
    "bay area", "sf bay area", "silicon valley", "midwest", "east coast", "west coast", "washington dc", "dc", "sf",
    "nyc", "new york", "usa", "united states",
)  # fmt: skip
_BEFORE = r"(?:\b(?:based\s+in|close\s+to|in|near|around|from|outside)\s+(?:the\s+)?(?:(?:downtown|greater)\s+)?)"


def read(text: str) -> tuple[list[str], list[str]]:
    """The kinds of job someone wants, and those they don't: "ML engineer, data analyst or MLOps, no sales" is three
    and one."""
    text = re.sub(_IT + r"|^\s*or\b", lambda m: m.group().upper(), text, flags=re.I)  # "it support", "or nurse"
    text = re.sub(r"\bremote\s+sensing\b", "remote-sensing", text, flags=re.I)  # a trade, not a place to work
    text = _without_places(_WAY.sub(" ", _AMOUNT.sub(" ", text)))
    text = _BUT.sub("not", _ABOUT_ME.sub(", ", text))
    wanted: list[str] = []
    unwanted: list[str] = []
    for sentence in _SENTENCE.split(text):
        listing = False  # after "no sales", so "marketing or retail" is more of the same, or what they want instead
        parts = sentence.split(",")
        for n, part in enumerate(parts):
            said, *refused = _NOT.split(part)
            if listing and not refused:
                listing = not _LIST.search(part)
                continue
            # "or" parts two wishes only between them: "OR nurse" is an operating room nurse
            wanted += re.split(r"(?<=\S)\s+or\s+", said, flags=re.I)
            no = [" ".join(p.split()) for r in refused for p in _LIST.split(r)]
            unwanted += no
            more = next((p for p in parts[n + 1 :] if _LIST.search(p) or _NOT.search(p)), "")
            listing = any(kind(p) and not _TERMS.issuperset(p.lower().split()) for p in no) and bool(_LIST.search(more))
    wanted = [" ".join(w.split()) for w in wanted]
    wanted = [p for p in wanted if kind(p) and not _is_town(p) and not _HOURS.issuperset(p.lower().split())]
    wanted = [p for p in wanted if not _LEVEL.fullmatch(p)] or wanted  # the level is for the filter, beside a job
    asked = [set(kind(p)) for p in wanted]
    unwanted = [p for p in unwanted if kind(p) and not any(a.issuperset(kind(p)) for a in asked)]
    return wanted[:MOST], unwanted[:MOST]


def kind(part: str) -> list[str]:
    """The words (stems) of a wish that say what kind of job it is."""
    return [
        w for raw in part.split() if raw.lower().strip("().!?\"'") not in _ASIDE
        for w in words.words(raw) if w not in _ASIDE and re.search(r"[^\W\d_]", w)
    ]  # fmt: skip


def plain(part: str) -> str:
    """A wish as the model reads it: "would love to be a full stack engineer" is a "full stack engineer". The rest of a
    sentence would pull in other jobs."""
    said = part.split()
    tells = [False, *(bool(kind(word)) for word in said), False]
    return " ".join(
        word
        for n, word in enumerate(said, 1)
        if tells[n] or (word.lower() in _BESIDE and (tells[n - 1] or tells[n + 1]))
    )


# ---- places -----------------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _places() -> re.Pattern:
    """Big U.S. towns, states and areas, with what stands before them ("in the") and after ("TX", "area")."""
    towns = [n for n in world.towns() if n not in _NOT_TOWNS]
    names = "|".join(re.escape(n) for n in sorted({*towns, *STATE_BY_NAME, *_AREAS}, key=len, reverse=True))
    return re.compile(rf"{_BEFORE}?\b({names})\b(?:(,?\s+)([a-z]{{2}})\b)?(?:\s+(?:area|metro)\b)?", re.I)


def _without_places(text: str) -> str:
    """The text without the places it names."""

    def cut(m: re.Match) -> str:
        """What stays of a town and the two letters after it, which may be a word: "Austin or Dallas"."""
        town = world.city(m.group(1))
        after = (m.group(3) or "").upper()
        return " " if not after or after in (town.states if town else ()) else f" {m.group(2)}{m.group(3)}"

    text = _places().sub(cut, text)
    codes = "|".join(sorted(STATES))
    text = re.sub(rf"\b((?:[A-Z][\w.'-]*\s+){{0,2}}[A-Z][\w.'-]*),?\s+({codes})\b", _without_town, text)
    sure = "|".join(sorted(STATES.keys() - _WORK_TOO))
    return re.sub(rf"{_BEFORE}?\b(?:{sure})\b|\bin\s+(?:MA|PA|CT|MD|VA)\b(?=\s*(?:$|[,;.]))", " ", text)


def _without_town(m: re.Match) -> str:
    """ "Nurse Mobile, AL" without the town: any town that the state has."""
    said, state = m.group(1).split(), m.group(2)
    for n in range(len(said)):
        town = world.city(" ".join(said[n:]))
        if town and state in town.states:
            return " ".join(said[:n]) + " "
    return m.group()


def _is_town(part: str) -> bool:
    """Whether a whole part is a U.S. town: "nurse, Akron"."""
    got = world.city(part)
    return bool(got and got.country == "US") and part.lower() not in _NOT_TOWNS
