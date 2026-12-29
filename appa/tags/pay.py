"""Salary: the posted pay range as yearly numbers (hourly x 2080, weekly x 52, monthly x 12).

Order: a range in the source's own salary field, then pay ranges in the text, then one labelled figure
("Base Salary: $114,660", "$30.00/hour"). A number counts only when it sits next to pay words
("salary", "base pay", "per hour", "compensation") and not next to money that isn't the salary
(funding, revenue, stipends, relocation, OTE, "can add $20k in bonuses"). When the text gives several
ranges (by level or by city) the result spans all of them. A single number from a list ("$172k/yr")
is an estimate, not the posted range, and is ignored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from appa.tags.text import around

CURRENCY = {"$": "USD", "usd": "USD", "us$": "USD", "£": "GBP", "gbp": "GBP", "€": "EUR", "eur": "EUR",
            "ca$": "CAD", "c$": "CAD", "cad": "CAD", "a$": "AUD", "aud": "AUD"}  # fmt: skip
CUR = r"(?:US\$|CA\$|C\$|A\$|\$|£|€|USD|CAD|EUR|GBP|AUD)"
# 120,000 / 120,000.00 / 45.000 (European thousands) / 30.50 / 150 with an optional k
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d{1,3}(?:\.\d{3})+(?![\d,])|\d+(?:\.\d{1,2})?"
UNIT = (
    r"(?:\s*(?:/|per|an|a|each)[\s-]*|\s+)?(?P<unit>hour|hr|hourly|year|yr|annum|annually|annual|month|mo|monthly|"
    r"week|wk|weekly)?\b"
)
DASH = r"\s*(?:-|–|—|to|and)\s*"
RANGE = re.compile(
    # "$35/hour to $55/hour": the unit may come after the first number too
    rf"(?P<c1>{CUR})\s?(?P<a1>{NUM})\s*(?P<k1>[kK]\b)?\s*(?P<c2>{CUR})?"
    rf"(?:\s*(?:/|per|an|a)\s*(?:hour|hr|year|yr|month|mo|week|wk)\b)?{DASH}(?P<c3>{CUR})?\s?(?P<a2>{NUM})\s*"
    rf"(?P<k2>[kK]\b)?\s*(?P<c4>{CUR})?{UNIT}"
    # "165,200.00 - 223,600.00 USD annually", "90000-130000 USD/annual"
    rf"|(?<![\d.,])(?P<b1>{NUM})\s*(?P<l1>[kK]\b)?\s*(?P<c5>{CUR})?{DASH}(?P<b2>{NUM})\s*(?P<l2>[kK]\b)?\s*"
    rf"(?P<c6>{CUR}){UNIT.replace('unit', 'unit2')}",
    re.I,
)
SINGLE = re.compile(rf"(?P<c1>{CUR})\s?(?P<a1>{NUM})\s*(?P<k1>[kK]\b)?\s*(?P<c2>{CUR})?{UNIT}", re.I)
PAY_WORDS = re.compile(
    r"salary|compensation|\bpay\b|\bpaid\b|\bearn|pay range|wage|hourly|annual|base|per hour|/hr|/hour|rate\b",
    re.I,
)
NOT_PAY = re.compile(
    r"raised|funding|series [a-e]\b|valuation|revenue|billion|million|\barr\b|investors?|backed|\baum\b|"
    r"bonus of|sign[- ]on|signing|referral|relocation|tuition|reimburs\w+|401|stipend|wellness|allowance|"
    r"equipment|home office|grants?\b|award|prize|donat\w+|quota|budget|per month for",
    re.I,
)
# A label just before a figure that makes it extra pay, not the salary ("OTE", "Total Potential Earnings:").
EXTRA_LABEL = re.compile(
    r"on[- ]target earnings|\bote\b|total (?:potential )?(?:earnings|compensation|cash)|bonus(?:es)? (?:of|up to)\b|"
    r"\bcommissions?\b(?! or bonus)",
    re.I,
)
EXTRA_JUST_BEFORE = re.compile(r"\b(?:adds?|additional|extra|plus)\s*(?:up to\s*)?$", re.I)  # "can easily add $20k"
STRONG_PAY = re.compile(r"salary|pay range|base pay|compensation range|hourly rate|pay rate|wage", re.I)
# A single figure counts when a pay label sits right before it, or "paid / earn" with a unit.
SINGLE_LABEL = re.compile(
    r"(?:salary|base pay|pay|compensation|hourly rate|pay rate|wage)\s*(?:is|of|for this position is)?\s*:?\s*$"
    r"|\b(?:paid|earn|earns|estimated to be)\s*$",
    re.I,
)


@dataclass(frozen=True)
class Pay:
    """A yearly pay range."""

    min: int | None = None
    max: int | None = None
    currency: str | None = None
    rule: str = ""
    quote: str = ""


def _num(a: str, k: str | None) -> float:
    """'120,000' -> 120000, '45.000' -> 45000, '150' with 'k' -> 150000."""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", a):
        a = a.replace(".", "")
    v = float(a.replace(",", ""))
    return v * 1000 if k else v


def _yearly(lo: float, hi: float, unit: str | None, window: str) -> tuple[float, float] | None:
    """Turn a range into yearly numbers, guessing the unit from its size and nearby words when unstated."""
    u = (unit or "").lower()
    if not u:
        if re.search(r"hourly|per hour|/hr|an hour", window, re.I) or hi < 300:
            u = "hour"
        elif re.search(r"\bmonthly\b|per month|/mo", window, re.I) and hi < 30000:
            u = "month"
        elif lo >= 15000:
            u = "year"
        else:
            return None
    if u.startswith("h"):
        f, ok = 2080, 7 <= lo <= 500 and hi <= 1000
    elif u.startswith("mo"):
        f, ok = 12, 500 <= lo <= 50000
    elif u.startswith("w"):
        f, ok = 52, 200 <= lo <= 20000
    else:
        f, ok = 1, 15000 <= lo <= 2_000_000
    return (lo * f, hi * f) if ok and hi >= lo else None


def _currency(*marks: str | None) -> str | None:
    """The currency code from the symbols or codes next to the numbers."""
    for m in marks:
        if m:
            return CURRENCY.get(m.lower())
    return None


def _extra(text: str, start: int) -> bool:
    """Whether the words just before a figure mark it as extra pay (OTE, bonus, "adds $20k")."""
    return bool(
        EXTRA_LABEL.search(text[max(0, start - 45) : start])
        or EXTRA_JUST_BEFORE.search(text[max(0, start - 25) : start])
    )


def _ranges(text: str) -> list[tuple[float, float, str, int, int]]:
    """Every pay range in the text with pay words around it: (yearly lo, yearly hi, currency, start, end).

    A range with no pay words of its own still counts when it sits in a list next to one that has them
    ("Senior Engineer: $152,000-$228,000 / Staff Engineer: $181,000-$272,000 ... Pay within range").
    """
    found, near = [], []
    for m in RANGE.finditer(text):
        g = m.groupdict()
        if g["a1"]:
            a1, k1, a2, k2, unit = g["a1"], g["k1"], g["a2"], g["k2"], g["unit"]
            cur = _currency(g["c1"], g["c2"], g["c3"], g["c4"])
        else:
            a1, k1, a2, k2, unit = g["b1"], g["l1"], g["b2"], g["l2"], g["unit2"]
            cur = _currency(g["c5"], g["c6"])
        if not cur:
            continue
        if k2 and not k1 and float(a1.replace(",", "")) < 1000:
            k1 = k2  # "$120-150k"
        window = text[max(0, m.start() - 150) : m.end() + 60]
        if _extra(text, m.start()):
            continue
        if NOT_PAY.search(text[max(0, m.start() - 80) : m.end() + 30]) and not STRONG_PAY.search(window):
            continue
        y = _yearly(_num(a1, k1), _num(a2, k2), unit, window)
        if not y:
            continue
        item = (y[0], y[1], cur, m.start(), m.end())
        (found if PAY_WORDS.search(window) or unit else near).append(item)
    for item in near:
        if any(abs(item[3] - f[4]) < 250 or abs(f[3] - item[4]) < 250 for f in found):
            found.append(item)
    found.sort(key=lambda f: f[3])
    return found


def _single(text: str) -> Pay:
    """One labelled pay figure: "Base Salary: $114,660", "paid $15 an hour", "$30.00/hour"."""
    for m in SINGLE.finditer(text):
        g = m.groupdict()
        before = text[max(0, m.start() - 40) : m.start()]
        labelled = SINGLE_LABEL.search(before)
        if not (labelled or (g["unit"] and STRONG_PAY.search(text[max(0, m.start() - 150) : m.start()]))):
            continue
        if not g["unit"] and not labelled:
            continue
        if _extra(text, m.start()) or NOT_PAY.search(text[max(0, m.start() - 60) : m.end() + 30]):
            continue
        if re.search(r"\b(?:up to|starting(?: at)?|from|at least|minimum)\s*$", before, re.I):
            continue  # a floor or a ceiling, not the pay
        if text[m.end() : m.end() + 1] == "+":
            continue
        cur = _currency(g["c1"], g["c2"])
        v = _num(g["a1"], g["k1"])
        near = text[max(0, m.start() - 60) : m.end() + 40]
        if not g["unit"] and v < 1000 and not re.search(r"hourly|per hour|/hr|an hour", near, re.I):
            continue  # "Pay $10 for the eligibility screener": a small sum with no unit isn't a wage
        y = _yearly(v, v, g["unit"], text[max(0, m.start() - 150) : m.end() + 40])
        if y and cur:
            return Pay(round(y[0]), round(y[1]), cur, "salary.text.single", around(text, m.start(), m.end()))
    return Pay()


def salary(text: str, hint: str) -> Pay:
    """The posted yearly pay range from the source's salary field or the text."""
    if hint:
        found = _ranges(hint if PAY_WORDS.search(hint) else f"salary {hint}")
        if found:
            lo, hi, cur, _, _ = found[0]
            return Pay(round(lo), round(hi), cur, "salary.hint", f"source label: {hint}")
    if not text:
        return Pay()
    found = _ranges(text)
    if found:
        cur = found[0][2]
        same = [f for f in found if f[2] == cur]
        lo, hi = min(f[0] for f in same), max(f[1] for f in same)
        first = same[0]
        return Pay(round(lo), round(hi), cur, "salary.text", around(text, first[3], first[4]))
    return _single(text)
