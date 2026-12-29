"""Level: who the job is for (new grad, entry, intern, mid, senior), from the title, source labels and years.

Order: intern words in the title, then senior words, then new-grad and entry words (an entry title that
asks for 3+ years is `mixed`), then rungs (I entry, II-III mid, IV+ senior; but "Supervisor I" and "Engineering
Manager I" lead people, so their "I" says nothing); then required years; then the source's own
label; then explicit wording in the text ("new grads welcome"). Title words are read by family:
"Lead Cashier", "Staff Nurse", "Senior Living" and "Associate" alone are not levels.

A years range also says which levels the job is open to (`covers`): "2-4 years" counts as entry and
mid, and a range from 0 to senior years ("0-10 years") makes the level `any`, shown under every band.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from appa.tags.years import Years

# Words that look like levels but aren't, removed before the title is read.
NOT_LEVEL = re.compile(
    r"\binternal\w*|\binternational\w*|\binternist\w*|\bsenior (?:living|care|center|services|housing|community|"
    r"communities|citizens?|residents?|adults?|health|markets?)\b|\bstaff(?:ing)? (?:nurse|accountant|pharmacist|"
    r"assistant|attorney|physician|therapist|psychologist|chaplain|writer|photographer|auditor|accounting|"
    r"agency|augmentation)\b|\bstaffing\b|\bprincipal(?:'s)? (?:office|investigator)\b|\bmid[- ]market\b|"
    r"\bmember of (?:the )?(?:[\w-]+ ){0,2}staff\b|\bMTS\b",
    re.I,
)
INTERN = re.compile(
    r"\bintern(?:s|ship|ships)?\b|\bco-?op\b|\bwerkstudent\w*|\bworking student\b|\bstudent (?:worker|assistant|"
    r"researcher|trainee)\b|\bsummer (?:analyst|associate|scholar|student)s?\b|\bpraktik(?:um|ant)\w*|\bstagiaire\b|"
    r"\byear in industry\b|\b(?:industrial|sandwich) placement\b|\bplacement (?:year|student)\b",
    re.I,
)
# "Intern Program Manager", "Intern Recruiter": the job manages interns.
INTERN_MANAGER = re.compile(
    r"\bintern(?:ship)?s? (?:program )?(?:manager|recruit\w*|coordinator|director|lead)\b", re.I
)
NEW_GRAD = re.compile(
    r"\bnew[\s-]?(?:college )?grad(?:uate)?s?\b|\brecent (?:college |university )?grad(?:uate)?s?\b|"
    r"\b(?:university|college|campus) (?:grad(?:uate)?s?|hires?|recruiting|program)\b|\bcampus\b(?= hire)|"
    r"\bgraduates? welcome\b|\bgrad(?:uate)? (?:engineer|developer|analyst|scientist|trainee|program(?:me)?|scheme)\b|"
    r"\bearly[\s-]careers?\b|\bearly[\s-]professionals?\b|\b(?:class of|cohort) 20\d\d\b|"
    r"\b20\d\d (?:new grad|graduates?|university grad)\w*|\bgraduate,? 20\d\d\b|\bfresh(?:er)?[\s-]grad(?:uate)?s?\b|"
    # "Graduate Software Engineer", "Graduate Talent Trainee", "Quantitative Trader Graduate"
    r"^(?:20\d\d\s+)?graduate (?:[\w&+-]+ ){0,2}(?:engineer|developer|analyst|scientist|trader|trainee|consultant|"
    r"programmer)s?\b|\b(?:engineer|developer|analyst|scientist|trader|consultant) graduates?\b|"
    r"\bgraduate (?:[\w&+-]+ ){0,3}trainees?\b",
    re.I,
)
ROLE = (
    r"(?:engineer|developer|analyst|scientist|sde|swe|associate|specialist|technician|accountant|designer|consultant|"
    r"programmer|administrator|representative|coordinator|inspector|manager|architect|auditor|writer|planner|"
    r"officer|nurse|assistant|operator|mechanic|clerk|agent|researcher|tester|partner|advisor|investigator)"
)
ENTRY = re.compile(
    rf"\bentry[\s-]?level\b|\bjunior\b|\bjr\.?(?=\s|$|,)|\b{ROLE}\s*,?\s*-?\s*L1\b(?![\w.-]|/(?:I|2))|"
    rf"\b{ROLE}\s*,?\s*(?:I|1)\s*/\s*(?:II|2)\b",
    re.I,
)
SENIOR = re.compile(
    r"\bsenior\b|\bsr\.?(?=\s|$|,|-)|\bstaff\b|\bprincipal\b|\bdistinguished\b|\bdirector\b|\bvp\b|\bs?vp\b|"
    r"\bvice president\b|\bhead of\b|\bchief\b|\bc[etfoi]o\b|\bexecutive director\b|\bmanaging director\b",
    re.I,
)
MID = re.compile(r"\bmid[\s-]?level\b|\bintermediate\b", re.I)

# Rungs on a job ladder: "Engineer I", "Biller II", "Assembler 2", "Account Manager, Level 1", "Expert III".
# I/1 is entry, II-III/2-3 mid, IV+/4+ senior. Roman numerals count after any word; digits only after a
# role word or "Level". Not rungs: "Tier I/II", "Phase II", "Title I", "Type 1", "World War II", "I&C",
# "JTAC-I", "IV Therapy", "Site 4", "2nd Shift", "4 day week", "5-Axis", "3+ years".
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}
RUNG_ROLE = (
    r"(?:engineer|developer|analyst|scientist|sde|swe|associate|specialist|technician|tech|accountant|designer|"
    r"consultant|programmer|administrator|admin|representative|rep|coordinator|inspector|manager|mgr|architect|"
    r"auditor|writer|planner|officer|nurse|assistant|operator|mechanic|clerk|agent|researcher|tester|partner|advisor|"
    r"investigator|installer|assembler|handler|biller|banker|teller|expert|machinist|processor|scheduler|buyer|"
    r"trainer|editor|chemist|physicist|therapist|estimator|surveyor|drafter|draftsman|welder|electrician|generalist|"
    r"recruiter|paralegal|controller|examiner|adjuster|underwriter|appraiser|custodian|librarian|counselor|"
    r"worker|attendant|aide|cook|driver|plumber|carpenter|fitter|machine operator|level|lvl)"
)
_RUNG_AFTER = (
    r"(?![\w&/+]|\.\d|\s*[-\u2013\u2014~]\s*(?:i{1,3}|iv|v|vi|\d+)\b|\s*(?:x\b|st\b|nd\b|rd\b|th\b|shifts?\b|"
    r"days?\b|weeks?\b|hours?\b|hrs?\b|years?\b|yrs?\b|yoe\b|axis\b|to\s+\d|or\s+(?:more|\d)))"
)
RUNG_DIGIT = re.compile(rf"\b{RUNG_ROLE}\s*,?\s*[-:]?\s*\(?\s*(?:level\s*)?([1-7])\b{_RUNG_AFTER}", re.I)
# "Architect I 1330": a broken "|" before a requisition number, not a rung.
RUNG_ROMAN = re.compile(rf"(?<![\w&/.\-])(vii|vi|iv|v|iii|ii|i)\b(?!\s+\d{{3,}}){_RUNG_AFTER}", re.I)
# Words before a Roman numeral that make it something other than a rung.
NOT_RUNG_BEFORE = re.compile(
    r"(?:phase|part|title|tier|class|type|stage|chapter|section|schedule|division|war|site|unit|zone|ward|"
    r"building|bldg|shift|wave|cohort|group|pod|area|district|region|henry|louis|george|charles|king|queen|"
    r"pope|edward|james|william|elizabeth|world|grade|step|band|dsm|crew|team|appendix|article|volume|vol)\W*$",
    re.I,
)
# "Engineering Manager I", "Supervisor I", "Project Superintendent 1": the first rung of running a team or a
# project, usually after years of doing the work, so it isn't read as entry level. The years asked decide.
LEADER_RUNG_1 = re.compile(
    r"\b(manager|mgr|supervisor|superintendent|foreman|forewoman|foreperson)\s*,?\s*[-:(]?\s*(?:(?:level|lvl)\s*|L)?"
    r"(?:I|1)\b(?:\s*/\s*(?:II|2)\b)?",
    re.I,
)
# Managers of accounts, cases or a product rather than of people: their "I" is a beginner's rung.
NOT_LEADER = re.compile(r"\b(?:account|relationship|success|case|product)\s+(?:manager|mgr)\b", re.I)
# Roman "I" and "V" are words in other places: "Can I", "V-Neck"; and "IV" at the start is intravenous.
NOT_RUNG_FIRST = re.compile(r"^\s*(?:iv|i|v)\b", re.I)
# Level words in the body text that say who the job is for.
TEXT_NEW_GRAD = re.compile(
    r"\b(?:new|recent) (?:college |university )?grad(?:uate)?s? (?:are )?(?:welcome|encouraged)\b|"
    r"\b(?:ideal|perfect|designed) for (?:recent|new) (?:college |university )?grad(?:uate)?s?\b|"
    r"\bthis (?:is an? )?(?:new|recent) grad(?:uate)? (?:role|position|program)\b|"
    # "Undergraduate degree conferred in 2025 or 2026", "graduating between December 2026 and June 2027"
    r"\bdegree (?:conferred|completed|awarded|earned) (?:in|by|between) (?:\w+ )?20\d\d\b|"
    r"\bgraduating (?:in|by|between) (?:\w+ )?20\d\d\b",
    re.I,
)
TEXT_ENTRY = re.compile(
    r"\b(?:this|it) is an? entry[\s-]level (?:[\w-]+ ){0,2}(?:role|position|opportunity|job)\b|"
    r"(?:^|\n)\s*(?:experience(?: range)?:\s*)?(?:an? )?entry[\s-]level (?:role|position)\b",
    re.I,
)
# The body says who it hires: "We're hiring Senior/Lead Engineers", "We are seeking a Senior or Staff Engineer".
HIRE = r"(?:we(?:'|’)re|we are|we're|is|are)\s+(?:currently\s+|now\s+)?(?:hiring|looking for|seeking|searching for)\s+"
TEXT_SENIOR = re.compile(
    rf"\b{HIRE}(?:an?\s+|our (?:first|next)\s+)?(?:senior|sr\.?|staff|principal)\b(?!\s+(?:living|care|citizens?))",
    re.I,
)
# Wording that says the job is not for beginners: a new-grad or entry label from the source can't stand.
TEXT_EXPERIENCED = re.compile(
    rf"{TEXT_SENIOR.pattern}|\b{HIRE}(?:an?\s+)?(?:highly\s+|very\s+)?(?:experienced|seasoned)\b", re.I
)
NOT_NEW_GRAD = re.compile(r"\b(?:not|isn't) (?:a |an )?(?:new|recent)[\s-]grad(?:uate)?\b", re.I)

# "Lead" as a role ("Strategic Partnerships Lead", "Team Lead", "Lead Engineer"); not sales leads or the metal.
LEAD = re.compile(
    r"\blead\b(?!\s*(?:-\s*)?(?:gen(?:eration)?|qualif\w*|abatement|paint|based|times?|poisoning|hazard\w*|"
    r"nurtur\w*|management|routing|scor\w*|developments?|lists?)\b)",
    re.I,
)
# Where "Lead" is a shift, crew or classroom lead, not a level: "Lead Cashier", "Lead Teacher", "Shift Lead".
LEAD_NOT_LEVEL_FAMILIES = {
    "retail_hospitality", "education", "trades_manufacturing", "healthcare", "admin", "customer_support",
}  # fmt: skip
LEAD_NOT_LEVEL = re.compile(r"\b(?:shift|crew|line|floor|lifeguard|warehouse|store|kitchen|cleaning)\b", re.I)

HINT_LEVELS = {"new_grad", "entry", "intern", "mid", "senior"}


@dataclass(frozen=True)
class Level:
    """The level, the rule that set it and the quote."""

    value: str = "unconfirmed"
    rule: str = ""
    quote: str = ""
    covers: tuple[str, ...] = ()  # every band a years range spans; empty means just `value`


def _clean(title: str) -> str:
    """The title with look-alike words removed ("Senior Living", "Staff Nurse", "International")."""
    return NOT_LEVEL.sub(" ", title or "")


def rung(title: str) -> tuple[int, str] | None:
    """The ladder rung the title states ("Engineer III" is 3), and the words that said it."""
    m = RUNG_DIGIT.search(title)
    if m:
        return int(m.group(1)), m.group(0).strip()
    for m in RUNG_ROMAN.finditer(title):
        if m.start() == 0 or (NOT_RUNG_FIRST.match(title) and not title[: m.start()].strip()):
            continue
        if NOT_RUNG_BEFORE.search(title[: m.start()]):
            continue
        before = title[: m.start()].rstrip()
        word = re.search(r"[\w.]+$", before)
        return ROMAN[m.group(1).lower()], f"{word.group(0) if word else ''} {m.group(1)}".strip()
    return None


def title_level(title: str) -> tuple[str | None, str]:
    """The level the title alone states, and the words that said it."""
    t = _clean(title)
    if not NOT_LEADER.search(t):
        t = LEADER_RUNG_1.sub(r"\1", t)
    m = INTERN.search(t)
    if m and not INTERN_MANAGER.search(t):
        return "intern", m.group(0)
    s, g, e, d = SENIOR.search(t), NEW_GRAD.search(t), ENTRY.search(t), MID.search(t)
    s = s or _lead(t)
    r = rung(t) if not e else None
    if r:
        quote = _Quote(r[1])
        if r[0] == 1:
            if s:
                return "senior", s.group(0)  # "Senior Engineer I": the senior word wins over the rung
            e = quote
        elif r[0] <= 3:
            d = d or quote
        else:
            s = s or quote
    if s and not (g or e):
        return "senior", s.group(0)
    if s:
        return None, ""  # "Junior / Senior": the title names more than one level
    if g:
        return "new_grad", g.group(0)
    if e:
        return "entry", e.group(0)
    if d:
        return "mid", d.group(0)
    return None, ""


@dataclass(frozen=True)
class _Quote:
    """Words that said a level, shaped like a regex match for title_level."""

    text: str

    def group(self, _n: int = 0) -> str:
        return self.text


def _lead(title: str) -> re.Match | None:
    """'Lead' used as a role word in the title, unless the job family makes it a shift or classroom lead."""
    from appa.tags.family import family

    m = LEAD.search(title)
    if not m or LEAD_NOT_LEVEL.search(title) or family(title)[0] in LEAD_NOT_LEVEL_FAMILIES:
        return None
    return m


BANDS = ("new_grad", "entry", "mid", "senior")


def _band(n: int) -> str:
    """The level band a number of years falls in: 0 new grad, 1-2 entry, 3-5 mid, 6+ senior."""
    return "new_grad" if n == 0 else "entry" if n <= 2 else "mid" if n <= 5 else "senior"


def covered(y: Years) -> tuple[str, ...]:
    """The bands a closed years range spans ("2-4 years" is entry and mid); empty for "3+ years"."""
    if y.min is None or y.max is None:
        return ()
    return BANDS[BANDS.index(_band(y.min)) : BANDS.index(_band(y.max)) + 1]


def _from_years(y: Years) -> str:
    """The level that a required-years minimum points to. Zero years is new grad only when the range
    stops by 1 ("0-1 years", "no experience required"); "0-2 years" is entry, and so is a wide-open
    "0-5 years" (it takes beginners but isn't aimed at them)."""
    if y.min == 0:
        return "new_grad" if y.max is None or y.max <= 1 else "entry"
    if y.min <= 2:
        return "entry"
    if y.min <= 5:
        return "mid"
    return "senior"


def level(title: str, text: str, hint: str, y: Years) -> Level:
    """Decide the level from the title, the required years, the source's label and the text."""
    tl, words = title_level(title)
    has_years = y.min is not None
    yq = f"; asks {y.min}+ years: {y.quote}" if has_years else ""
    if tl == "intern":
        return Level("intern", "level.title.intern", title)
    if tl == "senior":
        return Level("senior", "level.title.senior", title)
    if tl in ("new_grad", "entry"):
        if has_years and y.min >= 3 and not y.soft:
            return Level("mixed", f"level.title.{tl}.years", f"{title}{yq}")
        if tl == "new_grad" and text and NOT_NEW_GRAD.search(text):
            return Level("entry", "level.title.new_grad.not", f"{title}; {NOT_NEW_GRAD.search(text).group(0)}")
        return Level(tl, f"level.title.{tl}", title)
    if tl == "mid":
        if has_years and y.min >= 6 and not y.soft:
            return Level("senior", "level.title.mid.years", f"{title}{yq}")
        return Level("mid", "level.title.mid", title)
    m = TEXT_SENIOR.search(text or "")
    if m and (not has_years or y.min >= 5):
        # "We're hiring Senior Engineers with 5+ YOE": the body names the level, and the years fit it
        return Level("senior", "level.text.senior", f"{m.group(0)}{yq}")
    if has_years:
        value = _from_years(y)
        if value == "new_grad" and text and NOT_NEW_GRAD.search(text):
            value = "entry"
        if y.min == 0 and TEXT_EXPERIENCED.search(text or ""):
            return Level()  # "0-6+ years" in a posting that says it wants experienced people
        if value == "new_grad" and TEXT_ENTRY.search(text or ""):
            value = "entry"  # "Entry-level role with up to 1 year": the posting names its own level
        cover = covered(y)
        if cover and cover[0] == "new_grad" and cover[-1] == "senior":
            return Level("any", "level.years.any", y.quote, cover)  # "0-10 years": open to every level
        return Level(value, "level.years", y.quote, cover if len(cover) > 1 else ())
    h = (hint or "").strip().lower()
    if h in HINT_LEVELS:
        if h == "new_grad" and text and NOT_NEW_GRAD.search(text):
            return Level()
        if h in ("new_grad", "entry") and TEXT_EXPERIENCED.search(text or ""):
            return Level()  # the text says the job is for experienced people: the label is wrong
        return Level(h, f"level.hint.{h}", f"source label: {h}")
    if text:
        m = TEXT_NEW_GRAD.search(text)
        if m:
            return Level("new_grad", "level.text.new_grad", m.group(0))
        m = TEXT_ENTRY.search(text)
        if m:
            return Level("entry", "level.text.entry", m.group(0))
    return Level()
