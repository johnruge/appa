"""Job type: full time, part time, contract, internship or temporary.

Order: intern words in the title (an internship is an internship whatever the ATS field says), then
other type words in the title ("Part Time Virtual Teacher", "(12 month contract)"), then the ATS's
employment type, then a labelled line or a sentence about this job in the text ("Employment Type: Full
time", "This is a part-time opportunity", "6 Month Contract Role").
"""

from __future__ import annotations

import re

from appa.tags.level import INTERN, INTERN_MANAGER, NOT_LEVEL
from appa.tags.text import around

HINTS = {
    "full_time": "full_time", "full-time": "full_time", "fulltime": "full_time", "full time": "full_time",
    "full_time_regular": "full_time", "regular": "full_time", "permanent": "full_time",
    "part_time": "part_time", "part-time": "part_time", "parttime": "part_time", "part time": "part_time",
    "contract": "contract", "contractor": "contract", "freelance": "contract", "contract_to_hire": "contract",
    "internship": "internship", "intern": "internship",
    "temporary": "temporary", "temp": "temporary", "seasonal": "temporary",
}  # fmt: skip

TITLE = [
    ("part_time", re.compile(r"\bpart[- ]?time\b", re.I)),
    ("contract", re.compile(r"\bcontract(?:or)?\b(?! (?:manager|management|specialist|administrator|negotiator|"
                            r"analyst|attorney|lawyer|review|compliance))|\bfreelance\b|\b1099\b|\bc2c\b", re.I)),
    ("temporary", re.compile(r"\btemporary\b|\btemp\b|\bseasonal\b", re.I)),
    ("full_time", re.compile(r"\bfull[- ]?time\b", re.I)),
]  # fmt: skip

TYPE = r"(full[- ]?time|part[- ]?time|contract(?:or)?|temporary|seasonal|freelance|internship|co-?op|regular|permanent)"
TEXT = re.compile(
    rf"^\W*(?:employment|job|position|work|worker|time)\s*(?:type|status|category|classification)\s*:?\s*{TYPE}\b"
    rf"|\b(?:this|the)\s+(?:is\s+an?\s+|role\s+is\s+(?:an?\s+)?|position\s+is\s+(?:an?\s+)?|job\s+is\s+(?:an?\s+)?)?"
    rf"{TYPE}(?:,\s*[\w-]+)?\s+(?:\w+\s+)?(?:role|position|job|opportunity|engagement|assignment)\b"
    rf"|\b(?:this|the)\s+(?:role|position|job)\s+is\s+{TYPE}\s*[.,]"
    r"|\b(\d{1,2}|six|twelve|three)[- ](?:month|week)s?\s+(?:temporary|contract|fixed[- ]term)\b"
    r"|\b(1099|w-?2|corp[- ]to[- ]corp|c2c)\s+contract\b"
    r"|\b(?:hourly\s+)?(contractor) engagement\b"
    # a header line of facts: "San Francisco | Onsite | Full-time", "Full-Time, W-2"
    rf"|[|•·][ \t]*{TYPE}[ \t]*(?=[|•·,]|$)|^[ \t]*{TYPE}[ \t]*(?=[|•·,])",
    re.I | re.M,
)


def _kind(word: str) -> str:
    """Map a type word from the text to a job_type value."""
    w = word.lower().replace("-", " ").replace("_", " ")
    if w.startswith("full") or w in ("regular", "permanent"):
        return "full_time"
    if w.startswith("part"):
        return "part_time"
    if w.startswith(("intern", "co op", "coop")):
        return "internship"
    if w in ("temporary", "seasonal") or w.startswith("temp"):
        return "temporary"
    return "contract"


def job_type(title: str, text: str, hint: str) -> tuple[str, str, str]:
    """'full_time' / 'part_time' / 'contract' / 'internship' / 'temporary' / 'unknown', with rule and quote."""
    t = NOT_LEVEL.sub(" ", title or "")
    if INTERN.search(t) and not INTERN_MANAGER.search(t) and not re.search(r"\bstudent worker\b", t, re.I):
        return "internship", "job_type.title.internship", title
    hits = {k for k, p in TITLE if p.search(t)}
    if len(hits) == 1:
        k = hits.pop()
        return k, f"job_type.title.{k}", title
    h = HINTS.get((hint or "").strip().lower())
    if h:
        return h, f"job_type.hint.{h}", f"source label: {hint}"
    if not text:
        return "unknown", "", ""
    kinds = {}
    for m in TEXT.finditer(text):
        word = next(g for g in m.groups() if g)
        if word.isdigit() or word.lower() in ("six", "twelve", "three"):  # "6 month contract"
            k = "temporary" if "temporary" in m.group(0).lower() else "contract"
        else:
            k = _kind(word)
        kinds.setdefault(k, m)
    if len(kinds) == 1:
        k, m = next(iter(kinds.items()))
        return k, f"job_type.text.{k}", around(text, m.start(), m.end())
    return "unknown", "", ""
