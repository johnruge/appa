"""The main points of a posting, in its own words: what the person would do and what the employer asks for.

Rules only: find the section under a heading such as "What you'll do" or "Requirements" and take its first
lines. The points are short quotes that help someone decide whether to open the employer's page, never a copy
of the posting: at most MAX_POINTS a section, MAX_WORDS a point, and a third of the text altogether. How many were
left out is kept too, so the page can say that the posting goes on. A posting without such headings gives none; a
wrong point is worse than a missing one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Bump when a rule changes; the poller then picks the points of every posting again.
VERSION = 2
MAX_POINTS = 10
MAX_WORDS = 60  # nearly every point is shorter, so a sentence is almost never cut
MAX_SHARE = 3  # the points together are at most one part in this many of the text

_YOU = r"you(?:'ll| will|'d| would)?(?: be)?"
_KIND = r"(?:key|main|primary|core|essential|general|major|principal|job|role|position|your|daily|typical)"
_BIG = rf"(?:{_KIND}\s+(?:and\s+)?)*"
_WORK = r"(?:duties|responsibilities|accountabilities|job functions|functions|tasks)"
DUTIES = re.compile(
    r"^(?:here's |here is )?(?:"
    rf"what {_YOU} (?:do(?:ing)?|own|work(?:ing)? on|be responsible for|get to do)"
    r"|how you(?:'ll| will) (?:make an impact|contribute|spend your time)"
    rf"|{_BIG}{_WORK}(?: (?:and|&) {_WORK})?"
    r"|(?:a )?(?:typical )?day[- ](?:to[- ]day|in the life)(?: (?:duties|responsibilities))?"
    r"|description of work|in this role,? you(?:'ll| will)(?: be)?|as an? .{3,50},? you(?:'ll| will)(?: be)?"
    r"|you will|you'll|the (?:job|work)|what the job involves|what this role (?:does|involves)"
    r"|your (?:role|mission|impact)|scope of work)"
    r"(?: (?:include|of the (?:role|job|position)|in this role|here))?$",
    re.I,
)
_HAVE = r"(?:qualifications?|requirements?|skills?|experience|competencies|education|abilities|knowledge)"
_MUST = (
    r"(?:(?:minimum|basic|required|key|job|position|role|essential|core|must[- ]have|your|the|general|candidate)\s+)*"
)
ASKS = re.compile(
    rf"^(?:{_MUST}{_HAVE}(?:(?:,| and| &|/| or) {_HAVE})*"
    r"|knowledge, skills,? (?:and|&) abilities"
    r"|what (?:we're|we are|we) (?:looking|look) for(?: in you)?|who (?:we're|we are) looking for|who you are"
    r"|about you|what you(?:'ll| will)? (?:need|bring)(?: to (?:succeed|thrive|the (?:role|table|team)))?"
    r"|what you should have|must[- ]haves?|you (?:have|bring|are|might be a (?:good )?fit if you)"
    r"|you(?:'ll| will) (?:need|have|bring)|to be successful(?: in this role)?|is this you"
    r"|your (?:profile|background)|required|what it takes|we're looking for|ideal candidate)"
    r"(?: (?:include|for (?:this|the) (?:role|job|position)))?$",
    re.I,
)
# A bullet that only gives a job's terms or a slogan says nothing about the work.
_NOT_A_POINT = re.compile(
    r"\b(?:equal opportunity|salary range|pay range|base (?:salary|pay)|401\(?k|paid time off|health insurance|"
    r"e-verify|privacy (?:notice|policy)|accommodations?|click here|apply (?:now|today))\b|https?://|www\.|\S@\S",
    re.I,
)
_CUT = re.compile(  # the posting broke off here
    r"\b(?:and|or|the|to|of|with|an?|for|in|by|from|as|into|within|including|between|our|your|their|its|which)$|\($",
    re.I,
)
_BULLET = re.compile(r"^\s*(?:[-•·*–—▪◦●‣○■➢✓✔]|\d{1,2}[.)]|o(?=\s{2,}))\s*")
_SENTENCE = re.compile(
    r"(?<=[a-z0-9)][.!?])(?<![eE]\.g\.)(?<!i\.e\.)(?<!etc\.)(?<! vs\.)(?<! no\.)"
    r"(?<!\b[SJDM]r\.)(?<!\bSt\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\b[ei]g\.)(?<!\bie\.)(?<!\bex\.)(?<!\bincl\.)(?<!\bapprox\.)\s+(?=[A-Z])"
)
_FRAGMENT = re.compile(r"\s*[a-z,.;:)$&]")  # an unbulleted line that starts like this continues the line above


@dataclass(frozen=True)
class Points:
    """The first points of the posting's duties and of what it asks for; empty where it has no clear section."""

    duties: tuple[str, ...] = ()
    asks: tuple[str, ...] = ()
    more: int = 0  # how many other points those sections have


def _heading(line: str) -> str:
    """A line as a heading is compared: straight quotes, no markup, no "(Responsibilities)" aside, no closing colon."""
    text = re.sub(r"\([^)]*\)", " ", line.replace("’", "'"))
    return re.sub(r"\s+", " ", text.strip(" \t#*_:-–—•.?!|")).strip()


def _is_heading(line: str) -> bool:
    """Whether a line reads as the start of another section: short, unfinished, and not a bullet."""
    text = _heading(line)
    if not text or _BULLET.match(line) or len(text) > 60 or line.rstrip().endswith((".", ",", ";")):
        return False
    words = text.split()
    capitals = sum(w[0].isupper() for w in words if w[0].isalpha())
    return line.rstrip().endswith(":") or text.isupper() or (len(words) <= 8 and capitals >= max(1, len(words) - 3))


def _point(line: str) -> str:
    """A line as a point: no bullet, its first sentence, and at most MAX_WORDS words."""
    text = re.sub(r"\s+", " ", _BULLET.sub("", line)).strip()
    text = re.sub(r"^[^\w(\"'“‘~$£€#+<>]+", "", text)  # an emoji used as a bullet
    text = _SENTENCE.split(text, maxsplit=1)[0]
    words = text.split()
    if len(words) > MAX_WORDS:
        return " ".join(words[:MAX_WORDS]).rstrip(",;:–—-") + "…"
    return text.rstrip(" ;,")


def _whole(lines: list[str]) -> list[str]:
    """The lines that say something, with each bullet that was broken over several lines put back together."""
    out: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        last = out[-1].rstrip() if out else ""
        broken = _FRAGMENT.match(line) and last[-1:] not in ".!?:" or _CUT.search(last)
        if last and broken and _BULLET.match(last) and not _BULLET.match(line) and not _starts_section(line):
            out[-1] = re.sub(r"\( | (?=[,.;:)])", lambda m: m[0].strip(), f"{last} {line.strip()}")
        else:
            out.append(line)
    return out


def _starts_section(line: str) -> bool:
    """Whether a line is one of the headings the points are found under."""
    return bool(DUTIES.match(_heading(line)) or ASKS.match(_heading(line)))


def _section(lines: list[str], heading: re.Pattern) -> list[str]:
    """The points under the first matching heading that has any."""
    for i, line in enumerate(lines):
        if _BULLET.match(line) and not line.lstrip().startswith(("*", "–", "—")) or not heading.match(_heading(line)):
            continue
        out: list[str] = []
        bulleted = False
        for after in lines[i + 1 :]:
            if _starts_section(after):
                if out:
                    break
                continue  # "Requirements" then "Education": the points are under the second
            bullet = bool(_BULLET.match(after))
            if not bullet and _FRAGMENT.match(after):  # a sentence broken over lines: what came before it is cut too
                out = out[:-1]
                break
            if not bullet and (bulleted or _is_heading(after)):
                if out:
                    break
                if _is_heading(after):
                    continue
            point = _point(after)
            if len(point.split()) < 3 or _NOT_A_POINT.search(point) or _CUT.search(point) or point[-1] == ":":
                continue
            bulleted = bulleted or bullet
            out.append(point)
        if out:
            return out
    return []


def points(text: str) -> Points:
    """The main points of a posting's text."""
    lines = _whole((text or "").splitlines())
    duties, asks = _section(lines, DUTIES), _section(lines, ASKS)
    asks = [a for a in asks if a not in duties]
    found = len(duties) + len(asks)
    del duties[MAX_POINTS:], asks[MAX_POINTS:]
    # Short postings: drop points from the longer list until what is left is a quote, not the posting.
    while (duties or asks) and sum(map(len, duties + asks)) * MAX_SHARE > len(text):
        (duties if len(duties) > len(asks) else asks).pop()
    kept = len(duties) + len(asks)
    return Points(tuple(duties), tuple(asks), found - kept if kept else 0)
