"""The words search treats as the same, the words that mean a level, and related roles.

This table is versioned in code: change VERSION whenever you change a row, so saved readings and tests
can tell which table produced them. Every term and expansion is written in search_text() form
(lowercase, letters/digits/+/#, single spaces).

Rules:
- EQUIVALENT: an abbreviation and what it stands for. A search for either finds both: the term is
  ORed with its expansions, never replaced by them.
- RELATED: similar but different roles. Only offered as suggestions, never merged into results
  ("forward deployed engineer" is not "solutions engineer": one builds, the other mostly sells).
- LEVEL_WORDS: phrases that mean a level. They become a level filter and leave the title match,
  because most entry-level titles don't say "entry level".
"""

from __future__ import annotations

VERSION = 1

EQUIVALENT: dict[str, tuple[str, ...]] = {
    "fde": ("forward deployed engineer",),
    "fwd": ("forward",),
    "swe": ("software engineer",),
    "sde": ("software development engineer", "software engineer"),
    "sre": ("site reliability engineer",),
    "ml": ("machine learning",),
    "ai": ("artificial intelligence",),
    "eng": ("engineer", "engineering"),
    "dev": ("developer", "development"),
    "mgr": ("manager",),
    "mgmt": ("management",),
    "jr": ("junior",),
    "sr": ("senior",),
    "assoc": ("associate",),
    "asst": ("assistant",),
    "ops": ("operations",),
    "rn": ("registered nurse",),
    "lpn": ("licensed practical nurse",),
    "cna": ("certified nursing assistant",),
    "np": ("nurse practitioner",),
    "acct": ("accountant", "accounting"),
    "pm": ("product manager", "project manager"),
    "qa": ("quality assurance",),
    "ux": ("user experience",),
    "hr": ("human resources",),
    "ae": ("account executive",),
    "sdr": ("sales development representative",),
    "bdr": ("business development representative",),
    "rep": ("representative",),
    "coord": ("coordinator",),
    "admin": ("administrator", "administrative"),
    "dir": ("director",),
    "vp": ("vice president",),
    "infra": ("infrastructure",),
    "sys": ("systems",),
    "fullstack": ("full stack",),
    "frontend": ("front end",),
    "backend": ("back end",),
}

RELATED: dict[str, tuple[str, ...]] = {
    "fde": ("solutions engineer", "customer engineer", "implementation engineer"),
    "forward deployed engineer": ("solutions engineer", "customer engineer", "implementation engineer"),
    "swe": ("software developer",),
    "software engineer": ("software developer",),
    "data analyst": ("business analyst",),
    "data scientist": ("machine learning engineer",),
    "product manager": ("product owner",),
    "rn": ("licensed practical nurse",),
    "registered nurse": ("licensed practical nurse",),
}

LEVEL_WORDS: dict[str, str] = {
    "new grad": "new_grad",
    "new grads": "new_grad",
    "new graduate": "new_grad",
    "new graduates": "new_grad",
    "recent grad": "new_grad",
    "recent graduate": "new_grad",
    "recent graduates": "new_grad",
    "entry level": "entry",
    "junior": "entry",
    "jr": "entry",
    "intern": "intern",
    "interns": "intern",
    "internship": "intern",
    "internships": "intern",
    "co op": "intern",
    "coop": "intern",
}


def reverse() -> dict[str, tuple[str, ...]]:
    """Each expansion mapped back to the terms that stand for it ("software engineer" -> swe, sde)."""
    out: dict[str, list[str]] = {}
    for term, expansions in EQUIVALENT.items():
        for e in expansions:
            out.setdefault(e, []).append(term)
    return {k: tuple(v) for k, v in out.items()}
