"""Small text helpers the tag rules share: quotes, sentences and the section a phrase sits in."""

from __future__ import annotations

import re

MAX_WORDS = 25

NUM_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "twenty": 20,
}
# A count of years written as digits or words: "3", "three", "2.5".
NUM = r"(\d{1,2}(?:\.5)?|" + "|".join(NUM_WORDS) + r")"


def number(s: str) -> int:
    """Turn '3', 'three' or '2.5' into a whole number of years (2.5 rounds down to 2)."""
    s = s.lower()
    if s in NUM_WORDS:
        return NUM_WORDS[s]
    return int(float(s))


def snippet(s: str, words: int = MAX_WORDS) -> str:
    """A short quote: whitespace collapsed, at most about 25 words."""
    return " ".join((s or "").split()[:words])


def around(text: str, start: int, end: int, before: int = 80, after: int = 80) -> str:
    """The quote around a match, cut at line breaks so it stays on the posting's own line."""
    a = max(0, start - before)
    b = min(len(text), end + after)
    nl = text.rfind("\n", a, start)
    if nl != -1:
        a = nl + 1
    nl = text.find("\n", end, b)
    if nl != -1:
        b = nl
    words = text[a:b].split()
    if len(words) > MAX_WORDS:
        # keep the match itself in view: drop words from the far side of the longer end
        head = len(text[a:start].split())
        keep_before = min(head, 8)
        words = words[head - keep_before :][:MAX_WORDS]
    return " ".join(words)


def sentence(text: str, start: int, end: int, limit: int = 300) -> tuple[int, int]:
    """The bounds of the sentence or line around a match (stops at '.', ';', '!', '?' or a newline)."""
    a = max(0, start - limit)
    cut = max(text.rfind(c, a, start) for c in ".;!?\n")
    a = cut + 1 if cut != -1 else a
    b = min(len(text), end + limit)
    ends = [i for i in (text.find(c, end, b) for c in ".;!?\n") if i != -1]
    # "U.S." and "e.g." are not sentence ends: skip periods right after a single capital letter or 'e.g'
    b2 = min(ends) if ends else b
    while b2 < b and text[b2] == "." and re.search(r"(?:\b[A-Z]|\be\.g|\bi\.e)$", text[max(0, b2 - 3) : b2]):
        nxt = [i for i in (text.find(c, b2 + 1, b) for c in ".;!?\n") if i != -1]
        b2 = min(nxt) if nxt else b
    return a, b2


# Headings that open a "nice to have" list, and headings that open the must-have list.
PREFERRED_HEADING = re.compile(
    r"^\W*(?:(?:additional (?:preferred )?(?:qualifications|skills)|bonus|preferred|desired|desirable|"
    r"nice[\s-]to[\s-]haves?|plus(?:es)?|good[\s-]to[\s-]have|it'?s a plus|extra credit|"
    r"what would make you stand out|you might also have|we'?d love (?:it )?if|even better if|"
    r"what (?:we|we'd) value)\b[^\n]{0,60}"
    r"|[^\n]{0,30}\b(?:preferred|desired|bonus|nice[\s-]to[\s-]have)\s+(?:qualifications?|skills?|experience|"
    r"requirements?)\W*)$",
    re.I | re.M,
)
REQUIRED_HEADING = re.compile(
    r"^\W*(?:(?:minimum|basic|required|requirements|must[\s-]haves?|what you(?:'ll)? (?:need|bring)|qualifications|"
    r"what we (?:require|need|expect)|eligibility(?: requirements?| criteria)?|"
    r"who you are|you have|about you|what we(?:'re| are) looking for|you(?:'ll)? (?:should )?have|"
    r"skills (?:and|&) experience|education (?:and|&) experience|job requirements)\b[^\n]{0,60}"
    # "Experience" or "Knowledge" opens a list only as a short heading, not as a bullet ("Experience with X")
    r"|(?:(?:work |relevant |professional )?experience|knowledge)(?:\s*(?:&|and|/)\s*[\w ]{1,25})?\W*)$",
    re.I | re.M,
)
# Headings that close a "nice to have" list without opening another one ("Clearance:", "Travel, Physical
# and/or Government Mandated Requirements:", "Security clearance\n:").
NEUTRAL_HEADING = re.compile(
    r"^\W*[^\n:]{0,50}?\b(?:clearance|citizenship|eligibility|mandated|travel|physical|work authori[sz]ation|"
    r"location|compensation|salary|pay range|benefits|about (?:us|the company|the team))\b[^\n:]{0,30}\n?[^\S\n]*:\s*$",
    re.I | re.M,
)


def section(text: str, pos: int) -> str | None:
    """'preferred' or 'required' from the nearest heading line above pos, or None when there is none."""
    best, kind = -1, None
    # only whole lines above the one pos sits on can be its heading
    line_start = text.rfind("\n", 0, pos)
    if line_start <= 0:
        return None
    for pat, name in ((NEUTRAL_HEADING, None), (PREFERRED_HEADING, "preferred"), (REQUIRED_HEADING, "required")):
        for m in pat.finditer(text, 0, line_start):
            line = m.group(0)
            if len(line) > 90:  # a long line is prose, not a heading
                continue
            if m.start() > best or (m.start() == best and name):
                best, kind = m.start(), name
    return kind
