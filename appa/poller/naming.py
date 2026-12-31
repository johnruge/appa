"""Company names for boards that don't state one. Some feeds only know the board's own code (ADP's is a long ID, Ashby's
and Lever's a short word) or guess a name from the web address ("Bms", "Pgcareers"). The name we keep with the board
(sources.company, from the seed file or the list that led to it) is better than either.
"""

from __future__ import annotations

import re

from appa.feeds import Listing

NOT_NAMED = "Company not named"
_ID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)
_GUESSED = ("phenom", "eightfold")  # without a name on the site, these make one from its address
_FIRST_JOB = ("radancy_talentbrew",)  # takes the name on the first job, which may be a subsidiary's


def _plain(text: str) -> str:
    """Only the letters and digits, in lower case."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def placeholder(company: str, source: dict) -> bool:
    """Whether this company name is only the board's code, or a guess from its address."""
    if source["kind"] != "board":
        return False
    guessed = source["name"] in _GUESSED and _plain(company) in _plain(source["slug"])
    return company == source["slug"] or bool(_ID.match(company)) or guessed


def named(x: Listing, source: dict) -> Listing:
    """The listing with the board's real company name where the feed has none."""
    ours = " ".join((source["company"] or "").split())
    if not ours or _ID.match(ours) or ours == source["slug"]:
        return x.model_copy(update={"company": NOT_NAMED}) if _ID.match(x.company) else x
    if placeholder(x.company, source) or (source["kind"] == "board" and source["name"] in _FIRST_JOB):
        return x.model_copy(update={"company": ours})
    return x
