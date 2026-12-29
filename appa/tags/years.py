"""Years of experience: the minimum a posting requires, and the top of its range when it gives one.

Only required years count: "preferred", "nice to have", "a plus" and lines under a "Preferred" heading
don't. A degree ladder ("Bachelor's and 5 years, or Master's and 3 years") uses the Bachelor's path.
When several requirements are listed, the job needs all of them, so the largest minimum wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from appa.tags.text import NUM, around, number, section, sentence

YRS = r"(?:years?|yrs?\.?|yoe)"

# "up to 1 year", "two years or less", "entry level to 1 year": a ceiling, so the minimum is 0. A ceiling
# above 2 ("up to 7 years", "we keep data for up to 3 years") says nothing about the minimum and is skipped.
UP_TO = [
    re.compile(
        rf"\b(?:up to|less than|fewer than|no more than|not more than|under|maximum of|entry[\s-]level to)\s+{NUM}\s*"
        rf"(?:\(\d{{1,2}}\)\s*)?{YRS}",
        re.I,
    ),
    re.compile(rf"\b{NUM}\s*(?:\(\d{{1,2}}\)\s*)?{YRS}\s+or (?:less|fewer|under)\b", re.I),
]

YEAR_PATTERNS = [
    # 2-4 years / 2 to 4 years / between 2 and 4 years / 3-5+ years
    # "between Two (2) and Eight (8) years", "Ten (10) to fifteen (15) years"
    re.compile(
        rf"\b(?:between\s+)?{NUM}\s*(?:\(\d{{1,2}}\)\s*)?\+?\s*(?:-|–|—|~|〜|to|and)\s*{NUM}\s*(?:\(\d{{1,2}}\)\s*)?\+?\s*"
        rf"(?:full[- ]time\s+)?{YRS}",
        re.I,
    ),
    # 3+ years / 3 or more years / 3 plus years / five (5) years
    re.compile(
        rf"\b{NUM}\s*(?:\(\d{{1,2}}\)\s*)?(?:\+|plus\b|or more\b|or greater\b)\s*(?:full[- ]time\s+)?{YRS}", re.I
    ),
    # at least / a minimum of / minimum / no less than N years
    re.compile(
        rf"\b(?:at least|a minimum of|minimum of|minimum|min\.?|no less than|not less than)\s+(?:\w+\s+)?"
        rf"{NUM}\s*(?:\(\d{{1,2}}\)\s*)?\+?\s*(?:full[- ]time\s+)?{YRS}",
        re.I,
    ),
    # N years of (relevant) experience / N years' experience / N years working
    re.compile(
        rf"\b{NUM}\s*(?:\(\d{{1,2}}\)\s*)?{YRS}['’]?\s+(?:of\s+)?(?:[\w/&,-]+\s+){{0,6}}?"
        rf"(?:experience|work(?:ing)?\b|employment)",
        re.I,
    ),
    # "Experience: N years", "Exp:\n5 - 10yrs"
    re.compile(
        rf"\bexp(?:erience)?\.?\s*(?:required|level)?\s*:\s*{NUM}\s*(?:(?:-|–|to)\s*{NUM}\s*)?\+?\s*{YRS}", re.I
    ),
    # "About 2 years or more of backend experience"
    re.compile(rf"\b{NUM}\s*{YRS}\s+(?:or more|or greater)\b", re.I),
]

# The sentence must be about experience, or the number is something else (age, tenure, founding date...).
EXPERIENCE_WORDS = re.compile(
    r"experience|background|track record|industry|professional|hands-on|relevant|practical|working (?:in|with|as|on)|"
    r"work(?:ing)? history|in (?:a|an|the) (?:role|position)|post-?graduat|\bexp\.?\s*:|\byoe\b",
    re.I,
)
NOT_EXPERIENCE = re.compile(
    r"years? (?:old|of age)|\bage\b|founded|in business|anniversar|history of|for over|over the (?:past|last|next)|"
    r"warrant|\bvest(?:ed|ing|s)?\b|cliff|tenure|commitment|\binternal candidates\b|\bat the (?:firm|company)\b|"
    r"\bwithin (?:the )?(?:first|next)\b|retention|program(?:me)? length|"
    r"\bper year\b|years? in a row|years? running|since \d{4}|\bcompany\b(?! experience)",
    re.I,
)
# Wording that marks the years as a wish, not a requirement.
PREFERRED_BEFORE = re.compile(
    r"\b(?:preferably|ideally|bonus|nice to have|preferred|desired|optionally|plus if you have)\W*(?:\w+\W+){0,3}$",
    re.I,
)
PREFERRED_AFTER = re.compile(
    r"\b(?:is |are |strongly )?(?:preferred|desired|desirable|a plus|a big plus|nice to have|a bonus|an advantage|"
    r"advantageous|a strong plus|beneficial)\b",
    re.I,
)
FIRM_AFTER = re.compile(r"[^.;\n]{0,40}?\b(?:is |are )?(?:required|mandatory)\b", re.I)
DOING = re.compile(
    r"\s*(?:of\s+)?(?:in|as|at|with|on|building|working|leading|developing|designing|managing|shipping|writing|"
    r"running|owning|delivering|supporting|teaching|selling|doing)\b"
    r"|\s*of\s+(?:[\w/&-]+\s+){0,4}?(?:development|engineering|design|analysis|testing|programming|"
    r"administration)\b",
    re.I,
)
# The firm's own history ("Building on more than 30 years of investing experience, Point72 ..."): not a requirement.
HISTORY_BEFORE = re.compile(
    r"\b(?:building on|built on|draw(?:s|ing)? on|backed by|with|boasts?|boasting|has|have|brings?|bringing)\s+"
    r"(?:more than|over|nearly|almost|close to|some)\s+$",
    re.I,
)
# Openings that only a company uses about itself: no need to see "we" or "our" in the sentence.
HISTORY_ONLY = re.compile(r"\b(?:building on|built on|backed by|boasting)\s+\w+(?:\s+\w+)?\s+$", re.I)
FIRM = re.compile(r"\b(?:we|we'?ve|our|its|the (?:firm|company|team|business))\b", re.I)
# Years of one tool ("1+ year of experience with Kubernetes") are narrower than the job's main requirement.
TOOL_AFTER = re.compile(
    r"\s*(?:of\s+)?(?:(?:hands-on|professional|practical|working|direct|demonstrated)\s+)?experience\s+"
    r"(?:with|using|in using|working with)\b",
    re.I,
)
SOFT_BEFORE = re.compile(r"\b(?:typically|usually|generally|often|roughly)\b[^.\n]{0,40}$", re.I)
DEGREE = re.compile(
    r"\b(?:bachelor'?s?|master'?s?|ph\.?\s?d|doctorate|doctoral|mba|b\.?s\.?c?|m\.?s\.?c?|b\.?a\.?|m\.?a\.?|bs/ms|"
    r"degree|associate'?s|high school|ged|diploma)\b",
    re.I,
)
ADVANCED_DEGREE = re.compile(r"\b(?:master'?s?|ph\.?\s?d|doctorate|doctoral|mba|m\.?s\.?c?|graduate degree)\b", re.I)
BASE_DEGREE = re.compile(r"\b(?:bachelor'?s?|b\.?s\.?c?|b\.?a\.?|undergraduate)\b", re.I)
NO_DEGREE = re.compile(r"\b(?:high school|ged|diploma|associate'?s|without a degree|no degree|in lieu of)\b", re.I)
SUBSTITUTE = re.compile(
    r"\bin lieu of\b|\bsubstitut\w*|\binstead of a degree\b|\bin place of (?:a|the) degree\b|"
    r"\bis also acceptable\b|\bwill also be considered\b",
    re.I,
)
ZERO = re.compile(
    r"\bno (?:prior |previous |professional |work |paid |industry |formal )?experience (?:is )?"
    r"(?:required|necessary|needed)\b|\b(?:0|zero)\s*(?:\+\s*)?(?:years?|yrs?)\b(?! (?:old|of age))",
    re.I,
)


@dataclass(frozen=True)
class Mention:
    """One "N years" phrase found in the text."""

    lo: int
    hi: int | None
    preferred: bool
    degree: str  # 'base', 'advanced', 'none' (no degree), 'sub' (instead of a degree) or '' when none is named
    quote: str
    start: int
    tool: bool = False  # years with one tool ("2 years of experience with AWS"), not the main requirement


@dataclass(frozen=True)
class Years:
    """What the text says about required years."""

    min: int | None = None
    max: int | None = None
    quote: str = ""
    rule: str = ""
    zero_quote: str = ""  # set when the text explicitly asks for no experience
    soft: bool = False  # "typically 6-8 years": a guide, not a firm floor


# Where one rung of a degree ladder ends: ";", "OR", or an "or" that opens another rung ("or 7 years", "or a Master's").
RUNG = re.compile(
    r";|\bOR\b|\b(?i:or)\s+(?=(?:[\w,'’-]+\s+){0,3}?\d|(?i:(?:[\w-]+\s+){0,2}(?:bachelor|master|associate|ph\.?d|"
    r"high school|degree|a total)))"
)


def _degree_path(text: str, start: int, end: int) -> str:
    """Which degree path a years phrase belongs to: 'base', 'advanced', 'none', 'sub' (instead of a degree) or ''.

    The specific degree word in the same clause decides ("degree" alone doesn't): first the nearest one
    before the years, then the first one after ("7 years of experience with a bachelor's degree").
    Clauses split at "or" and ";". Years offered instead of a degree ("..., or 4 years of experience",
    "may be substituted for a degree", "in lieu of a degree") are 'sub'.
    """
    a, b = sentence(text, start, end, 200)
    before = text[a:start]
    after = text[end:b]
    cut = [m.end() for m in RUNG.finditer(before)]
    clause_before = before[cut[-1] :] if cut else before
    nxt = RUNG.search(after)
    clause_after = after[: nxt.start()] if nxt else after
    if (
        SUBSTITUTE.search(clause_after[:120])
        or SUBSTITUTE.search(clause_before[-60:])
        # "Bachelor's degree or equivalent years of work experience (4+ years)"
        or (DEGREE.search(before) and re.search(r"\bor (?:an? )?equivalent\b[^.;]{0,60}$", before, re.I))
        or re.match(r"\W*alternatively\b", before, re.I)
    ):
        return "sub"
    found = [m for m in DEGREE.finditer(before) if m.group(0).lower() != "degree"]
    # "5 years with a Master's degree ... OR 7 years": that degree goes with its own years, so this is no substitute
    own_years = found and re.search(
        rf"\b{NUM}\s*\+?\s*{YRS}", re.split(r"\bor\b|;", before[: found[-1].start()])[-1], re.I
    )
    if (
        found
        and not own_years
        and re.search(
            r"\bor\s+(?:at least\s+|a minimum of\s+|an? (?:additional|equivalent)\s+)?$",
            before[found[-1].end() :],
            re.I,
        )
    ):
        return "sub"  # "Bachelor's degree in X, or 4 years of experience"
    if NO_DEGREE.search(clause_after[:80]):
        return "none"  # "18 years of relevant experience without a degree"
    found = [m for m in DEGREE.finditer(clause_before) if m.group(0).lower() != "degree"]
    if found:
        word = found[-1].group(0)
    else:
        m = next((m for m in DEGREE.finditer(clause_after[:80]) if m.group(0).lower() != "degree"), None)
        if not m:
            return ""
        word = m.group(0)
    if ADVANCED_DEGREE.search(word):
        return "advanced"
    if BASE_DEGREE.search(word):
        return "base"
    if NO_DEGREE.search(word):
        return "none"
    return ""


def mentions(text: str) -> list[Mention]:
    """Every years-of-experience phrase in the text, with whether it is only preferred."""
    out: list[Mention] = []
    taken: list[tuple[int, int]] = []
    for pat in UP_TO + YEAR_PATTERNS:
        ceiling = pat in UP_TO
        for m in pat.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            nums = [g for g in m.groups() if g]
            try:
                vals = [number(g) for g in nums]
            except ValueError:
                continue
            if not vals or max(vals) > 30:
                continue
            lo = vals[0]
            hi = vals[1] if len(vals) > 1 else None
            if ceiling:
                if vals[0] > 2:
                    # "up to 7 years" is a ceiling, not a floor: it says nothing about the minimum
                    taken.append((m.start(), m.end()))
                    continue
                lo, hi = 0, vals[0]
            if hi is not None and hi < lo:
                continue
            a, b = sentence(text, m.start(), m.end())
            # "4+ years building full-stack products": a duration of doing something counts like "experience"
            doing = DOING.match(text, m.end())
            if not (EXPERIENCE_WORDS.search(text[a:b]) or doing):
                continue
            if NOT_EXPERIENCE.search(text[max(0, m.start() - 40) : m.end() + 30]):
                continue
            lead = text[max(a, m.start() - 40) : m.start()]
            if HISTORY_ONLY.search(lead) or (HISTORY_BEFORE.search(lead) and FIRM.search(text[a:b])):
                continue  # the firm's own history
            taken.append((m.start(), m.end()))
            before = text[max(a, m.start() - 40) : m.start()]
            # an aside about something else ("(apparel experience strongly preferred)") isn't about the years
            after = re.sub(r"\([^)]{15,}\)|\((?:ideally|preferably)[^)]*\)|\([^)]*$", "", text[m.end() : b])
            # "Minimum of 3 years", "5 years of experience required": firm wording beats a "Preferred" heading
            firm = bool(re.match(r"(?:at least|a minimum of|minimum)", m.group(0), re.I) or FIRM_AFTER.match(after))
            preferred = bool(
                PREFERRED_BEFORE.search(before)
                or PREFERRED_AFTER.search(after)
                or (section(text, m.start()) == "preferred" and not firm)
            )
            if text[m.end() : m.end() + 1] == "+" and hi is not None:
                hi = None  # "5-8+ years" is open-ended
            out.append(
                Mention(
                    lo,
                    hi,
                    preferred,
                    _degree_path(text, m.start(), m.end()),
                    around(text, m.start(), m.end()),
                    m.start(),
                    bool(TOOL_AFTER.match(text, m.end())),
                )
            )
    out.sort(key=lambda x: x.start)
    return out


def _bachelors_rungs(text: str, found: list[Mention]) -> list[Mention]:
    """Drop the non-Bachelor's rungs of each "A or B or C" ladder that has a Bachelor's rung."""
    drop: set[int] = set()
    groups: dict[tuple[int, int], list[Mention]] = {}
    for x in found:
        groups.setdefault(sentence(text, x.start, x.start + 1), []).append(x)
    for xs in groups.values():
        if len(xs) < 2 or not any(x.degree == "base" for x in xs):
            continue
        if not re.search(r"\bor\b", text[xs[0].start : xs[-1].start], re.I):
            continue  # all of them are required together
        drop.update(x.start for x in xs if x.degree != "base")
    return [x for x in found if x.start not in drop]


def required_years(text: str) -> Years:
    """The minimum (and maximum) years a posting requires, from its text."""
    if not text:
        return Years()
    found = mentions(text)
    zero = ZERO.search(text)
    zero_quote = ""
    if zero and section(text, zero.start()) != "preferred":
        zero_quote = around(text, zero.start(), zero.end())
    required = [x for x in found if not x.preferred]
    if not required:
        if zero_quote:
            return Years(min=0, quote=zero_quote, rule="years.zero", zero_quote=zero_quote)
        return Years()
    rule = "years.required"
    # Years offered instead of a degree are an alternative, not the requirement ("Bachelor's OR 2+ years in lieu").
    subs = [x for x in required if x.degree == "sub"]
    required = [x for x in required if x.degree != "sub"]
    # The main requirement, not a narrower one: years of one tool count only when nothing broader is asked.
    main = [x for x in required if not x.tool]
    if main:
        required = main
    elif subs:
        required = []  # the degree is the main requirement; the tool years sit beside it
    if not required:
        if zero_quote:
            return Years(min=0, quote=zero_quote, rule="years.zero", zero_quote=zero_quote)
        return Years()
    # Alternatives joined by "or" in one sentence are rungs of one ladder: keep the Bachelor's rung of each.
    rungs = _bachelors_rungs(text, required)
    if len(rungs) < len(required):
        required, rule = rungs, "years.ladder.bachelors"
    # A degree ladder: keep the Bachelor's path; drop rungs that belong to an advanced degree or to no degree.
    paths = {x.degree for x in required}
    if "base" in paths and paths & {"advanced", "none"}:
        required = [x for x in required if x.degree not in ("advanced", "none")]
        rule = "years.ladder.bachelors"
    elif "none" in paths and len(paths) > 1:
        # the no-degree rung is the longest path; the job's own requirement is the other one
        required = [x for x in required if x.degree != "none"]
        rule = "years.ladder"
    best = max(required, key=lambda x: x.lo)
    his = [x.hi for x in required if x.hi is not None and x.lo == best.lo]
    hi = max(his) if his else None
    soft = bool(SOFT_BEFORE.search(text[max(0, best.start - 60) : best.start]))
    return Years(min=best.lo, max=hi, quote=best.quote, rule=rule, zero_quote=zero_quote, soft=soft)
