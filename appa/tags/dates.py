"""Dates: the application deadline, the start date as written, and "start immediately".

A deadline needs explicit wording ("apply by", "applications close", "accepted until", "Posting End
Date") and a full date with a year. A start date is a season or month with a year, from the title
("Summer 2027 Internship", "2027 Start") or a sentence about starting ("you'd start in summer 2027").
"""

from __future__ import annotations

import re
from datetime import date

from appa.tags.text import around, sentence

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
    "nov": 11, "dec": 12,
}  # fmt: skip
MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
DATE = (
    rf"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?(?:({MONTH})\s+{DAY},?\s+(20\d\d)|{DAY}\s+({MONTH}),?\s+(20\d\d)"
    r"|(\d{1,2})/(\d{1,2})/(20\d\d)|(20\d\d)-(\d{2})-(\d{2}))"
)
DEADLINE = re.compile(
    r"(?:apply by|applications? (?:will )?(?:close|closes|due|deadline)|(?:application|posting) (?:deadline|end date|"
    r"close date|closing date)|closing date|deadline to apply|(?:will be )?accepted (?:through|until)|"
    r"accept applications (?:for this position )?until|(?:submit|receive) (?:\w+ ){0,3}applications? (?:\w+ ){0,3}by|"
    r"(?:window|posting) (?:for this opening )?will close(?: on)?|job posting will close)"
    r"\s*(?:on|:)?\s*(?:\w+\s+){0,2}?" + DATE,
    re.I,
)
SEASON = r"(?:summer|fall|autumn|winter|spring)"
TITLE_START = re.compile(
    rf"\b((?:{SEASON}|{MONTH})\s*,?\s*20\d\d)\b|\b(20\d\d\s+{SEASON})\b|\b(20\d\d)\s+start\b",
    re.I,
)
TEXT_START = re.compile(
    rf"\b(?:start(?:ing|s)?|begin(?:ning|s)?|start date(?: is)?|ideal start date is|available to start)\s+"
    rf"(?:\w+\s+){{0,4}}?(?:in|on|from|:)?\s*"
    rf"((?:early |mid-?|late )?(?:the )?(?:{SEASON}|{MONTH})(?: of)?,?\s+20\d\d)\b"
    rf"|\b(?:start|starting|begin)\s+(?:full[- ]time\s+)?in\s+(20\d\d)\b(?!\s*-)"
    # "Target start date: 12/01/2026"
    rf"|\b(?:(?:target|anticipated|expected|estimated|projected|desired)\s+)?start date\s*(?:is\s*)?:?\s*"
    rf"(\d{{1,2}}/\d{{1,2}}/20\d\d|20\d\d-\d{{2}}-\d{{2}}|{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d\d)\b",
    re.I,
)
# The company's own history ("Our core product, built starting in 2019"): not when the job starts.
HISTORY = re.compile(
    r"\b(?:built|founded|launched|created|developed|established|operating|grown|growing|began|incorporated|"
    r"been|since|ever)\W+$",
    re.I,
)
IMMEDIATE = re.compile(
    r"\b(?:start(?:ing)?|available|begin|join)\s+(?:date\s*:?\s*)?(?:\w+\s+){0,3}?(?:immediately|asap|as soon as "
    r"possible|right away)\b|\bimmediate (?:start|availability)\b|\bstart(?: date)?\s*:\s*(?:immediate(?:ly)?|asap)\b"
    r"|\bstarting now\b|\bon-?site[^.\n]{0,60}\basap\b",
    re.I,
)


# Things that start right away that aren't the job.
NOT_THE_JOB = re.compile(
    r"\b(?:review\w*|applications?|interview\w*|screening|recruit\w*|consider\w*|benefits?|coverage)\b", re.I
)


def _date(g: tuple) -> date | None:
    """A date from the DATE groups, or None when it isn't a real calendar day."""
    try:
        if g[0]:
            return date(int(g[2]), MONTHS[g[0][:3].lower()], int(g[1]))
        if g[3]:
            return date(int(g[5]), MONTHS[g[4][:3].lower()], int(g[3]))
        if g[6]:
            return date(int(g[8]), int(g[6]), int(g[7]))  # U.S. order: 02/23/2027
        if g[9]:
            return date(int(g[9]), int(g[10]), int(g[11]))
    except (ValueError, KeyError):
        return None
    return None


def deadline(text: str) -> tuple[date | None, str]:
    """The explicit application deadline in the text, and its quote."""
    for m in DEADLINE.finditer(text or ""):
        d = _date(m.groups())
        if d:
            return d, around(text, m.start(), m.end())
    return None, ""


def start_date(title: str, text: str) -> tuple[str | None, str, str]:
    """The start date as written ("Summer 2027", "2027"), with rule and quote."""
    m = TITLE_START.search(title or "")
    if m:
        val = " ".join(next(g for g in m.groups() if g).split())
        if m.group(2):  # "2027 Summer" -> "Summer 2027"
            year, season = val.split()
            val = f"{season.title()} {year}"
        return val, "start_date.title", title
    for m in TEXT_START.finditer(text or ""):
        if HISTORY.search(text[max(0, m.start() - 30) : m.start()]):
            continue
        val = re.sub(r"^(?:the )", "", next(g for g in m.groups() if g), flags=re.I)
        return " ".join(val.split()), "start_date.text", around(text, m.start(), m.end())
    return None, "", ""


def start_immediately(text: str) -> tuple[bool, str]:
    """True when the text says the job starts immediately / ASAP, and its quote."""
    for m in IMMEDIATE.finditer(text or ""):
        a, _ = sentence(text, m.start(), m.end())
        if NOT_THE_JOB.search(text[a : m.start()]):
            continue  # "Application review will begin immediately"
        return True, around(text, m.start(), m.end())
    return False, ""
