"""What someone says they want, in their own words: "ML engineer at a small company in Chicago, remote is fine, no
sales" is one kind of job, one thing to leave out, and three things the filters are for.
"""

from __future__ import annotations

import re

from appa.match import words
from appa.tags import place

MOST = 5  # "data analyst, business analyst" is two

# "it" is the trade ("it support") unless it is the pronoun ("I enjoy it", "it has to be remote").
_IT = (
    r"(?<!\bdo )(?<!\bmake )(?<!\blike )(?<!\blove )(?<!\benjoy )\bit\b"
    r"(?!['\u2019]|\s+(?:is|has|was|can|will|would|should|could|must|needs|pays|to|be)\b)"
)
_CLAUSE = r"[,;\n|]|(?<=\w{3})[.!?](?=\s|$)|\bbut\b"
_NOT = (
    r"\b(?:no|not|never|nor|neither|without|except(?:\s+for)?|excluding|avoid(?:ing)?|(?:other|rather)\s+than"
    r"|instead\s+of|(?:do|would|wo|ca)n['\u2019]?t)\b(?!\s+(?:only|just|necessarily)\b)"
)
_BUT = r"\b(?:anything|everything|any\s+\w+)\s+but\b"  # "anything but sales"
_WHERE = r"\b(?:based\s+in|close\s+to|in|near|around)\s+(?:the\s+)?([^,;]+)$"

# What the place reader doesn't take for a place.
_AREA = r"(?:the\s+)?(?:(?:sf\s+)?bay\s+area|midwest|(?:east|west)\s+coast)"

# Words about the wish or the employer, not the work. Pay, place, workplace, hours and visas have filters.
_ASIDE = frozenset(
    words.stem(w)
    for w in (
        "want wants like love enjoy prefer preferred preferably ideally looking look find seeking interested please "
        "maybe perhaps really mostly mainly something anything everything kind type sort open willing okay ok fine "
        "cool nice fun mind roles positions companies employer opportunity opportunities hours pay salary "
        "remote remotely hybrid onsite on-site in-person wfh flexible anywhere location relocate relocation based near "
        "close small big large startup start-up need needed require required degree visa sponsor sponsorship h1b h-1b "
        "full-time part-time fulltime parttime starting asap soon has have had get am d m ll ve re don isn"
    ).split()
)
# Towns that are also work.
_ALSO_WORK = frozenset({"baker", "college", "grants", "media", "post", "talent"})


def read(text: str) -> tuple[list[str], list[str]]:
    """The kinds of job someone wants, and those they don't: "ML engineer, data analyst or MLOps, no sales" is three
    and one. What says neither is left out."""
    text = re.sub(_IT + r"|^\s*or\b", lambda m: m.group().upper(), text, flags=re.I)  # "it support", "or nurse"
    text = re.sub(r"\bremote\s+sensing\b", "remote-sensing", text, flags=re.I)  # a trade, not a place to work
    wanted, unwanted = [], []
    placed = False
    for clause in re.split(_CLAUSE, re.sub(_BUT, "not", text, flags=re.I), flags=re.I):
        said, *refused = re.split(_NOT, clause, flags=re.I)
        # "or" parts two wishes only between them: "OR nurse" is an operating room nurse
        for part in re.split(r"(?<=\S)\s+or\s+", said, flags=re.I):
            part, placed = _without_place(" ".join(part.split()), after_place=placed)
            wanted.append(part)
        for part in refused:
            unwanted += re.split(r"\s+(?:or|and)\s+", " ".join(part.split()), flags=re.I)
    return [p for p in wanted if kind(p)][:MOST], [p for p in unwanted if kind(p)][:MOST]


def kind(part: str) -> list[str]:
    """The words (stems) of a wish that say what kind of job it is."""
    return [w for w in words.words(part) if w not in _ASIDE]


def plain(part: str) -> str:
    """A wish as the model reads it: "would love to be a full stack engineer" is a "full stack engineer". The rest of a
    sentence would pull in other jobs."""
    said = part.split()
    telling = [bool(kind(word)) for word in said]
    return " ".join(
        word
        for word, tells, before in zip(said, telling, [*telling[1:], False], strict=True)
        if tells or (before and word.lower() in ("full", "new"))
    )


def _without_place(part: str, after_place: bool) -> tuple[str, bool]:
    """The part without the place it names, and whether it says where. `after_place`: the part before did, so a state's
    letters are one too: MA is a state in "Boston, MA" and a medical assistant elsewhere."""
    if m := re.search(_WHERE, part, flags=re.I):
        return (part[: m.start()].strip() if _is_place(m.group(1)) else part), True
    if _is_place(part) and part.lower() not in _ALSO_WORK and (after_place or not re.fullmatch("[A-Z]{2}", part)):
        return "", True
    return part, False


def _is_place(text: str) -> bool:
    """Whether this is a place in the U.S. and nothing else."""
    text = re.sub(r"(?<=\w)\s+([a-z]{2})$", lambda m: ", " + m.group(1).upper(), text, flags=re.I)  # "houston tx"
    return place.places(text, "")[:1] == ("US",) or bool(re.fullmatch(_AREA, text, flags=re.I))
