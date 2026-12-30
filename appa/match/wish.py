"""What someone says they want, in their own words: "ML engineer at a small company in Chicago, remote is fine, no
sales" is one kind of job, and things the filters are for.

It goes by rules, and only cuts what it is sure of: a word too many in a wish does little, and a lost job word does
harm. What someone says no to isn't what they want, so it is passed over. It hides no job: a "no" that was misread
would cost them the jobs they came for.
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
# Where a wish begins or goes on: "no sales, looking for marketing", "anything but prefer nursing".
_WANTING = (
    r"(?:want\w*|wanna|looking|seeking|prefer\w*|interested|would(?=\s+(?:love|like|prefer|rather|enjoy)\b)|ideally"
    r"|mainly|mostly|maybe|perhaps|just|only|instead)\b"
)
_ON = rf"(?:(?!\b{_WANTING})[^,;.])*"  # up to there, or the end of the part
_EASY = (  # what someone doesn't mind, or isn't sure about
    r"\b(?:(?:(?:do|does|did|would)n['\u2019]?t|not)\s+(?:really\s+)?(?:mind|care|matter|know)"
    r"|(?:no|not)\s+(?:sure|picky|preference|matter|problem|idea|rush))\b"
)
# A "no" about the person, or about how sure they are, says nothing about the kind of job, and the rest is their wish:
# "no experience software engineer", "no IT experience, help desk".
_ABOUT_ME = re.compile(
    r"\b(?:no|without|with\s+no|(?:do|ca|wo)n['\u2019]?t(?:\s+(?:have|need|want\s+to))?|(?:not|un)\s*(?:able|willing)\s+to"
    r"|(?:do|can)\s*not(?:\s+(?:have|need|want\s+to))?)"
    rf"\s+(?:(?!{_WANTING})[\w/-]+\s+){{0,3}}?(?:experience|exp|degree|diploma|ged|ph\.?d|(?:master|bachelor)['\u2019]?s"
    r"|licen[sc]e|certifi\w+|certs?|car(?!\s+(?:sales|deal|wash|rental|parts|repair|detail))|relocat\w*"
    r"|commut\w*|visa|sponsorship|citizenship|clearance|background\s+check|drug\s+test)\b(?:\s+(?:is\s+)?(?:needed|required|necessary))?"
    rf"(?:\s+(?:in|with|as)\b{_ON})?"
    rf"|{_EASY}{_ON}|\bif\s+not\b,?(?:\s+then\b)?",
    re.I,
)
# The same when nothing else was said, so without commas: "dont mind nights cna or lpn".
_EASY_ABOUT = re.compile(
    rf"{_EASY}(?:\s+(?:about|if|what|where|which|how|when|with|as)\b{_ON}"
    r"|(?:\s+(?:the|any|and|or|on|location|work|working|pay|travel\w*|commut\w*|driving|days?|nights?|evenings?"
    r"|weekends?|holidays?|overtime|shifts?|hours)\b)*)",
    re.I,
)
# "anything but sales", and not "anything but I prefer nursing"
_BUT = re.compile(
    r"\b((?:anything|everything|any|all)(?:\s+(?!(?:but|is|are|ok|okay|fine|works|levels|experience|degree|mind|specific"
    rf"|particular)\b)[\w/-]+){{0,4}})\s+but\b(?!\s+(?:i\b|{_WANTING}))",
    re.I,
)
_ME = re.compile(r"\bME\b(?=\s+(?:or|and|new|grad\w*|intern\w*|entry|jobs?|roles?)\b)|(?<=\blevel )ME\b")
_SENTENCE = re.compile(r"[;\n|]|(?<=\w{3})[.!?](?=\s|$)|\bbut\b", re.I)
_NOT = re.compile(
    r"\b(?:no|not|never|nor|neither|none|nothing|without|except(?:\s+for)?|excluding|avoid(?:ing)?|hates?|dislikes?"
    r"|(?:other|rather)\s+than|instead\s+of|(?:tired|sick)\s+of|(?:do|does|did|is|are|was|would|should|wo|ca)n['\u2019]?t)\b"
    r"(?!\s+(?:only|just|necessarily|limited)\b)",
    re.I,
)
_UNABLE = re.compile(r"(?:ca|wo)n['\u2019]?t|never|without", re.I)  # "can't lift, driver or cook" lists what they want
_AGAIN = re.compile(  # with what may stand between a "no" and its verb: "I no longer want", "not super interested"
    r"\b(?:(?:i|longer|ever|even|actually|actively|currently|especially|honestly|particularly|personally|super)\s+)*"
    + _WANTING,
    re.I,
)
_OR = re.compile(r"\s+(?:or|and|nor)\s+", re.I)
_LEADING = re.compile(r"^\s*(?:(?:or|and|nor)\b\s*)+", re.I)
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
    "had hi hello hey thanks get getting am do does did doing going rather d m ll ve re don doesn didn isn aren "
    "won".split()
)
# Common words that are part of what a job is called when they stand beside another: "social work", "full stack".
_BESIDE = frozenset("company day days experience full new skills team teams time week work year years".split())
# When someone works says nothing about the kind of job, and a "no" to it isn't the start of a list of unwanted jobs.
_HOURS = frozenset(
    "1st 2nd 3rd first second third day days evening evenings holiday holidays morning mornings night nights overnight "
    "overnights overtime schedule shift shifts weekday weekdays weekend weekends call monday tuesday wednesday "
    "thursday friday saturday sunday mondays fridays saturdays sundays".split()
)
_TERMS = _HOURS | frozenset(
    "driving lifting travel traveling heavy standing late early hour rotating split graveyard mandatory".split()
)
# Letters that are a state and also work (a PA, an MA, CT scans, the OR; an ME, ID badges): a state right after a town
# or "in", and the last four also when they stand by themselves after a comma.
_WORK_TOO = frozenset({"AR", "CT", "DE", "MA", "MD", "MT", "OR", "PA", "PR", "VA"})
_WORK_MOSTLY = frozenset({"ID", "ME", "NM", "UT"})
_NOT_TOWNS = frozenset(
    {"baker", "college", "corona", "cypress", "grants", "mason", "media", "post", "providence", "talent"}
)
_AREAS = (
    "bay area", "sf bay area", "silicon valley", "midwest", "east coast", "west coast", "washington dc", "dc", "sf",
    "nyc", "new york", "usa", "united states",
)  # fmt: skip
_BEFORE = r"(?:\b(?:based\s+in|close\s+to|in|near|around|from|outside)\s+(?:the\s+)?(?:(?:downtown|greater)\s+)?)"


def read(text: str) -> list[str]:
    """The kinds of job someone wants: "ML engineer, data analyst or MLOps, no sales" is three."""
    return _read(text) or _read(_EASY_ABOUT.sub(", ", text))


def _read(text: str) -> list[str]:
    """The same, passing over all that someone doesn't mind."""
    text = re.sub(r"\b[Ii](?:m|ve)\b|\b[Ii]d(?=\s+(?:like|love|prefer|rather|be)\b)", "I", text)  # "im a nurse"
    text = re.sub(r"\bto\s+go\b|\bgo(?=\s+(?:into|back|anywhere)\b)", "to", text, flags=re.I)  # not the language Go
    text = re.sub(_IT + r"|^\s*or\b", lambda m: m.group().upper(), text, flags=re.I)  # "it support", "or nurse"
    text = re.sub(r"\bremote\s+sensing\b", "remote-sensing", text, flags=re.I)  # a trade, not a place to work
    text = re.sub(r"\bnon\s+(?=\w)", "non-", text, flags=re.I)
    # "Non-sales" would bring sales jobs, and "non-CDL driver" is a job
    text = re.sub(r"\bnon-(?!profit|cdl|destruct|emergen|ferrous)[\w-]+(?:\s+facing\b)?", " ", text, flags=re.I)
    text = _BUT.sub(r"\1 not", _without_places(_WAY.sub(" ", _AMOUNT.sub(" ", text))))
    text = _ME.sub("mechanical engineer", text)
    out: list[str] = []
    for sentence in _SENTENCE.split(text):
        parts = _ABOUT_ME.sub(", ", sentence).split(",")
        listing = 0  # how many parts after "no sales" are more of the same: "marketing or retail"
        for n, part in enumerate(parts):
            if listing:
                listing -= 1
                continue
            said, refused = _parted(part)
            # "or" parts two wishes only between them: "OR nurse" is an operating room nurse
            for wish in (w for s in said for w in re.split(r"(?<=\S)\s+or\s+", _unled(s), flags=re.I)):
                if not _is_place(wish, alone=n > 0):
                    out.append(" ".join(_unled(wish).split()))
            if any(_is_job(r) for r in refused):
                listing = _more(parts[n + 1 :])
    out = [p for p in out if kind(p) and not _only(p, _HOURS)]
    return ([p for p in out if not _LEVEL.fullmatch(p)] or out)[:MOST]  # the level is for the filter, beside a job


def _parted(part: str) -> tuple[list[str], list[str]]:
    """What a part says someone wants, and what it says no to: "data no sales just marketing" is two and one."""
    wanted, refused = [], []
    while m := _NOT.search(part):
        wanted.append(part[: m.start()])
        part = part[m.end() :]
        # "I don't want sales" begins with the word that begins a wish; "no sales, I want marketing" goes on with one
        again = next((a for a in _AGAIN.finditer(part) if kind(part[: a.start()])), None)
        end = again.start() if again else len(part)
        if not _UNABLE.fullmatch(m.group()):
            refused.append(part[:end])
        part = part[end:]
    return [*wanted, part], refused


def _more(parts: list[str]) -> int:
    """How many of the parts after "no sales" may be more that someone doesn't want: "retail or food" ends such a list.
    It could also be what they want instead, and then their résumé decides."""
    for n, part in enumerate(parts, 1):
        if _NOT.search(part) or _AGAIN.search(part):
            return 0
        sides = _OR.split(_unled(part))
        if (len(sides) > 1 or _LEADING.match(part)) and all(_is_job(side) for side in sides):
            return n
    return 0


def _unled(part: str) -> str:
    """A part without the "or" that it begins with, unless that is the operating room."""
    return re.sub(r"^\s*(?:(?:[Oo]r|[Aa]nd|[Nn]or)\b\s*)+", "", part)


def _is_job(part: str) -> bool:
    """Whether a part names a kind of job, and not only hours, a level or a place."""
    return bool(kind(part)) and not (_only(part, _TERMS) or _LEVEL.fullmatch(part.strip()) or _is_place(part))


def _only(part: str, terms: frozenset[str]) -> bool:
    """Whether a part says nothing but these words."""
    return all(word.lower().strip("().!?") in terms or not kind(word) for word in part.split())


def kind(part: str) -> list[str]:
    """The words (stems) of a wish that say what kind of job it is. "Non-CDL" is one word, not CDL, and says it only
    beside another."""
    out = []
    for raw in part.split():
        if raw.lower().strip("().!?\"'") in _ASIDE:
            continue
        said = words.words(raw)
        if re.match(r"\W*non-(?!profit)", raw, re.I):
            said = said[:1]
        out += [w for w in said if w not in _ASIDE and re.search(r"[^\W\d_]", w)]
    return out if any(not w.startswith("non-") or w.startswith("non-profit") for w in out) else []


def plain(part: str) -> str:
    """A wish as the model reads it: "would love to be a full stack engineer" is a "full stack engineer". The rest of a
    sentence would pull in other jobs."""
    said = part.split()
    tells = [False, *(bool(kind(f"{word} x") != kind("x")) for word in said), False]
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
    # "in MA or CT", also in small letters
    some = "|".join(sorted(STATES.keys() - {"AR", "HI", "IN", "OK", "OR", "PR"}))
    text = re.sub(
        rf"\b(?:in|near|around|from)\s+(?:{some})\b(?:(?:\s*[,/&]\s*(?:(?:or|and)\s+)?|\s+(?:or|and)\s+)(?:{some})\b)*"
        r"(?=\s*(?:$|[,;.]|or\b|and\b))",
        " ", text, flags=re.I,
    )  # fmt: skip
    sure = "|".join(sorted(STATES.keys() - _WORK_TOO - _WORK_MOSTLY))
    return re.sub(rf"{_BEFORE}?(?<![\w-])(?:{sure})\b(?!-\w)", " ", text)


def _without_town(m: re.Match) -> str:
    """ "Nurse Mobile, AL" without the town: any town that the state has."""
    said, state = m.group(1).split(), m.group(2)
    for n in range(len(said)):
        town = world.city(" ".join(said[n:]))
        if town and state in town.states:
            return " ".join(said[:n]) + " "
    return m.group()


def _is_place(part: str, alone: bool = False) -> bool:
    """Whether a whole part is a U.S. town or state: "nurse, Akron", "nurse, nj". `alone`: it stands after a comma."""
    name = " ".join(part.split())
    code = name.upper()
    if code in STATES and code not in _WORK_TOO and (alone or code not in _WORK_MOSTLY):
        return True
    got = world.city(name)
    return bool(got and got.country == "US") and name.lower() not in _NOT_TOWNS
