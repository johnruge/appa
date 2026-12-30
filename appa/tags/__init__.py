"""Tags: the facts people filter on, read from a posting by rules (no model).

`tag(posting)` returns a `Tags`. Rules fire only on explicit wording; when nothing explicit is found
the answer is "unknown" / "unconfirmed" / "not_mentioned". Every non-default value carries
`Evidence`: the rule that fired and a short quote (at most ~25 words) from the posting.

Order of trust for every tag: the ATS's structured fields and the source's own labels (hints) ->
the title -> labelled lines in the description ("Experience: 0-2 years") -> prose.

Values match the CHECK constraints on the jobs table (migrations/0001_init.sql).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from appa.tags.text import snippet

Level = Literal["new_grad", "entry", "intern", "mid", "senior", "unconfirmed", "mixed", "any"]
Sponsorship = Literal["yes", "no", "unknown"]
Citizenship = Literal["required", "not_mentioned"]
Clearance = Literal["required", "preferred", "not_mentioned"]
Workplace = Literal["remote", "hybrid", "onsite", "unknown"]
JobType = Literal["full_time", "part_time", "contract", "internship", "temporary", "unknown"]


@dataclass(frozen=True)
class Posting:
    """What the tagger reads. `text` is the description with hidden page text already removed."""

    title: str
    company: str = ""
    location: str = ""
    text: str = ""
    hints: dict[str, str] = field(default_factory=dict)  # appa.feeds.HINT_KEYS, from the source


@dataclass(frozen=True)
class Evidence:
    """Why a tag has its value: the rule that fired and a short quote."""

    tag: str  # the Tags field name
    value: str
    rule: str  # a stable rule id, e.g. "level.title.new_grad"
    snippet: str = ""  # a short quote from the title or text


@dataclass(frozen=True)
class Tags:
    """Every tag of one posting; defaults mean the posting didn't say."""

    level: Level = "unconfirmed"
    # Every level the job is open to: one for most jobs; a years range covers each band it spans
    # ("0-10 years" is new grad, entry, mid and senior, and its level is "any").
    levels: tuple[str, ...] = ()
    years_min: int | None = None
    years_max: int | None = None
    sponsorship: Sponsorship = "unknown"
    citizenship: Citizenship = "not_mentioned"
    clearance: Clearance = "not_mentioned"
    workplace: Workplace = "unknown"
    country: str | None = None  # ISO 3166 alpha-2
    region: str | None = None  # US state code
    # Every place the job is in, for the location filter: "US", "US-NY", "US-NY/New York", "GB/London"
    places: tuple[str, ...] = ()
    job_type: JobType = "unknown"
    family: str = "other"  # one of FAMILIES
    salary_min: int | None = None  # yearly
    salary_max: int | None = None
    salary_currency: str | None = None
    deadline: date | None = None
    start_date: str | None = None
    start_immediately: bool = False
    evidence: tuple[Evidence, ...] = ()


# Bump when any rule changes; the poller re-tags jobs with an older version.
VERSION = 9


def tag(posting: Posting) -> Tags:
    """Read every tag from a posting, each with the rule and quote that set it."""
    from appa.tags import dates, family, jobtype, level, pay, place, sponsorship, years

    title, text, h = posting.title or "", posting.text or "", posting.hints or {}
    ev: list[Evidence] = []

    def note(name: str, value, rule: str, quote: str) -> None:
        """Record why a tag got a non-default value."""
        if rule:
            ev.append(Evidence(name, str(value), rule, snippet(quote)))

    y = years.required_years(text)
    lv = level.level(title, text, h.get("level", ""), y)
    note("level", lv.value, lv.rule, lv.quote)
    if y.min is not None:
        note("years_min", y.min, y.rule, y.quote)
    sp = sponsorship.sponsorship(text, h.get("sponsorship", ""))
    note("sponsorship", *sp)
    country, region, where = place.country_region(posting.location, h.get("country", ""), title, text)
    cz = sponsorship.citizenship(title, text, h.get("citizenship_required", ""))
    if cz[0] == "required" and country and country != "US" and not cz[1].endswith(".hint"):
        # "FOR CANDIDATES SEEKING TO WORK IN US OFFICES ONLY: must be a U.S. person" on a job in Auckland
        cz = ("not_mentioned", "", "")
    note("citizenship", *cz)
    cl = sponsorship.clearance(title, text)
    note("clearance", *cl)
    wp = place.workplace(title, posting.location, text, h.get("remote", ""))
    note("workplace", *wp)
    if country:
        note("country", country, "place.country", where)
    if region:
        note("region", region, "place.region", where)
    jt = jobtype.job_type(title, text, h.get("employment_type", ""))
    note("job_type", *jt)
    fam, fam_words = family.family(title)
    if fam != "other":
        note("family", fam, "family.title", fam_words)
    else:
        fam, fam_words = family.engineering_manager(title, text)
        if fam != "other":
            note("family", fam, "family.text", fam_words)
    py = pay.salary(text, h.get("salary", ""))
    if py.min is not None:
        note("salary_min", py.min, py.rule, py.quote)
    dl, dl_quote = dates.deadline(text)
    if dl:
        note("deadline", dl.isoformat(), "deadline.text", dl_quote)
    sd, sd_rule, sd_quote = dates.start_date(title, text)
    note("start_date", sd, sd_rule, sd_quote)
    now, now_quote = dates.start_immediately(text)
    if now:
        note("start_immediately", True, "start.immediately", now_quote)
    return Tags(
        level=lv.value,
        levels=lv.covers or (lv.value,),
        years_min=y.min,
        years_max=y.max,
        sponsorship=sp[0],
        citizenship=cz[0],
        clearance=cl[0],
        workplace=wp[0],
        country=country,
        region=region,
        places=place.places(posting.location, h.get("country", ""), title, text),
        job_type=jt[0],
        family=fam,
        salary_min=py.min,
        salary_max=py.max,
        salary_currency=py.currency,
        deadline=dl,
        start_date=sd,
        start_immediately=now,
        evidence=tuple(ev),
    )
