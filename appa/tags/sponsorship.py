"""Work authorization: visa sponsorship (yes/no), U.S. citizenship required, security clearance.

Only explicit wording counts. "Must be authorized to work in the U.S." alone says nothing about
sponsorship. A citizenship-only job is citizenship=required, not sponsorship=no. List estimates
("H-1B: Likely (estimate)") are guesses and are ignored.
"""

from __future__ import annotations

import re

from appa.tags.text import around, section, sentence

SPONSOR = (
    r"(?:(?:u\.?s\.?\s+)?(?:visa|immigration|employment|work|h-?1-?b|green card|employer)[\s-]+(?:based\s+)?)*"
    r"(?:sponsorships?|sponsor(?:ing|ed)?)"
)
# "now or in the future", "currently or in the future", "now or at any time in the future"
FUTURE = r"(?:now|currently|presently|today),? (?:or|and/or) (?:at any (?:time|point) )?in the future,?"
SPONSOR_NO = re.compile(
    rf"\b(?:unable|not able|cannot|can ?not|can't|will not|won't|do not|don't|does not|doesn't|is not|are not|"
    rf"aren't|isn't|not (?:currently )?(?:in a position|offering|providing|considering))\s+(?:\w+\s+){{0,5}}?"
    rf"(?:to\s+)?(?:provide|offer|support|sponsor|consider|accommodate|eligible|available|extend)\w*\s+"
    rf"(?:\w+\s+){{0,5}}?{SPONSOR}"
    rf"|\b(?:cannot|can ?not|can't|unable to|not able to|will not|won't|do not|does not|don't|doesn't|"
    rf"aren't able to|are not able to|not in a position to)\s+(?:currently\s+)?sponsor\b"
    rf"|\bwithout (?:the )?(?:need (?:for|of)|requiring|requirement (?:of|for)|necessity of|restriction or)?\s*"
    rf"(?:current or future |now or in the future,? |present or future |future )?(?:\w+\s+){{0,2}}?{SPONSOR}"
    rf"|\bno\s+(?:\w+\s+){{0,2}}?{SPONSOR}\b(?!\s+(?:is\s+)?(?:required|needed))"
    rf"|\b{SPONSOR}\s+(?:\([^)]{{0,40}}\)\s+)?(?:is|are|will)\s+(?:\w+\s+){{0,2}}?(?:not|unavailable)\b"
    rf"|\b(?:not|in)eligible for\s+(?:\w+\s+){{0,3}}?{SPONSOR}"
    rf"|\bnot (?:offering|providing) (?:\w+\s+){{0,3}}(?:visa|{SPONSOR})"
    # "work authorization that does not now or in the future require sponsorship of a visa"
    rf"|(?:\bnot|n't)\s+(?:{FUTURE}\s+)?(?:currently\s+)?require\s+(?:\w+\s+){{0,2}}?{SPONSOR}"
    # "H-1B and STEM OPT candidates cannot be supported", "visa holders cannot be accommodated"
    rf"|\b(?:h-?1-?b|opt|cpt|visa)\b[\w\s/,-]{{0,40}}?\b(?:cannot|can ?not|can't|will not|won't|are not able to) be "
    rf"(?:supported|accommodated|sponsored|considered)\b"
    rf"|\b{SPONSOR}\s+(?:for|on)\s+(?:this|the)\s+(?:position|role|job)\s+is\s+not\s+(?:available|offered|possible)\b",
    re.I,
)
SPONSOR_YES = re.compile(
    rf"\b{SPONSOR}\s+(?:is\s+|may be\s+|will be\s+|can be\s+)?(?:available|provided|offered|supported)\b"
    rf"|\b(?:we|company|employer)\s+(?:will|can|do|does|is able to|are able to|is happy to|are happy to)\s+"
    rf"(?:\w+\s+){{0,2}}?(?:sponsor|provide|offer|support)\w*\s+(?:\w+\s+){{0,2}}?(?:visas?|h-?1-?b|{SPONSOR})"
    rf"|\bwe sponsor\b|\bsponsors? (?:h-?1-?b|work visas|visas)\b|\bvisa sponsorship:?\s*(?:yes|available)\b",
    re.I,
)
# "...does not now or in the future require sponsorship" says no only as a condition on applicants.
REQUIRE_CONTEXT = re.compile(r"\bauthori[sz]\w*|\bmust\b|\bfuture\b|\beligib\w*|\bonly\b|\bapplicants?\b", re.I)
# "without sponsorship for an export license" is about export controls, not visas.
# "unable to sponsor or obtain export licenses" too.
EXPORT_LICENSE = re.compile(r"\s+(?:or (?:obtain|secure|apply for)\s+|(?:for|of)\s+)(?:an?\s+)?export\b", re.I)
NEGATION_NEAR = re.compile(r"\b(?:not|cannot|can't|unable|won't|n't|no|never)\b", re.I)
# The no-sponsorship line covers only some candidates ("for entry-level candidates"): not this job as a whole.
PARTIAL = re.compile(r"\bfor (?:all|every|some|certain|entry[- ]level|campus)\b|\bexcept\b|\bhowever\b", re.I)

CITIZEN = re.compile(
    r"\b(?:must|required to|need to|will) (?:be|hold|possess|have) (?:a |an )?(?:\(\w{1,4}\)\s*)?(?:active )?"
    r"(?:u\.?s\.?a?\.?|united states|american) citizen(?:ship)?\b"
    # "United States Citizenship and position appropriate security clearance is required"
    r"|\b(?:u\.?s\.?a?\.?|united states) citizenship (?:and (?:\w+\s+){1,6}?)?(?:is|are) required\b"
    # a requirement line that is just "U.S. citizenship." / "U.S. Citizen and eligible for DoD Secret"
    r"|^\W*(?:be an? )?(?:u\.?s\.?a?\.?|united states) citizen(?:ship)?\b(?=\s*(?:[.;]?\s*$|and\b|with\b|required\b))"
    r"|\b(?:u\.?s\.?a?\.?|united states) citizenship (?:is |status is )?"
    r"(?:required|mandatory|necessary|a requirement)\b"
    r"|\brequires? (?:u\.?s\.?a?\.?|united states) citizenship\b|\b(?:u\.?s\.?a?\.?|united states) citizens? only\b"
    r"|\bonly (?:u\.?s\.?a?\.?|united states) citizens\b|\bcitizenship required\b"
    r"|\b(?:u\.?s\.?|united states) citizenship\s*(?:\(|-|–)\s*required"
    r"|\bmust be (?:a )?u\.?s\.? persons?\b|\bqualify as (?:a )?u\.?s\.? person\b"
    r"|\b(?:itar|ear|export[\s-]control\w*)\b[^.\n]{0,200}\bu\.?s\.? persons?\b"
    r"|\bu\.?s\.? persons?\b[^.\n]{0,200}\b(?:itar|ear|export[\s-]control\w*)\b",
    re.I | re.M,
)
# "U.S. citizen or permanent resident" (outside export control) is not citizenship-only.
CITIZEN_OR = re.compile(
    r"(?:,|/|\bor\b|\band\b)\s*(?:(?:a|an|have an?|be a)\s+)?(?:lawful |legal )?(?:u\.?s\.?\s+)?"
    r"(?:permanent residents?|green card|ead\b|authorized|employment authorization|lpr\b|national\b)",
    re.I,
)
# The agency in E-Verify boilerplate ("U.S. Citizenship and Immigration Services") is not a requirement.
AGENCY = re.compile(r"\s*(?:and|&)\s+immigration\b|\s+immigration services\b", re.I)
EXPORT = re.compile(r"\b(?:itar|ear|export|u\.?s\.? persons?)\b", re.I)

CLEARANCE_WORD = (
    r"(?:(?:security|government|federal|dod|doe|agency)\s+)?(?:clearance|ts\s*/\s*sci|top[\s-]secret|secret\b|"
    r"public trust|q clearance|l clearance|doe[\s-]?[ql]\b(?:\s+clearance)?)"
)
CLEARANCE = re.compile(
    rf"\b(?:active|current|interim|existing)\s+(?:[\w.]+\s+){{0,3}}?{CLEARANCE_WORD}"
    rf"|\b(?:must|required to|need to|will need to|should)\s+(?:[\w.]+\s+){{0,2}}?(?:hold|have|possess|obtain|maintain|"
    rf"be able to obtain|be eligible (?:to obtain|for))\s+(?:[\w.]+\s+){{0,4}}?{CLEARANCE_WORD}"
    rf"|\b(?:minimum of|at least)\s+(?:an?\s+)?(?:active\s+)?(?:[\w-]+\s+){{0,2}}?(?:level\s+)?(?:security\s+)?"
    rf"clearance\b"
    rf"|\b(?:ability|able|eligible|eligibility|willing(?:ness)?|capability|capable)\s+(?:[\w.]+\s+){{0,2}}?"
    rf"(?:to obtain|for|to get)\s+"
    rf"(?:and\s+maintain\s+)?(?:[\w.]+\s+){{0,6}}?{CLEARANCE_WORD}"
    rf"|\b(?:ts\s*/\s*sci|top[\s-]secret|secret|public trust)\b[^.\n]{{0,30}}\b(?:clearance|eligibility)\b"
    rf"[^.\n]{{0,25}}"
    rf"\b(?:required|is required|needed)\b"
    rf"|\b(?:clearance|ts\s*/\s*sci)\s*(?:is |level )?(?:required|needed|:\s*(?:active|ts|top secret|secret))\b"
    rf"|\b{CLEARANCE_WORD}\b[^.\n]{{0,30}}\b(?:is |are |would be )?(?:a plus|preferred|desired|nice to have|a bonus)\b"
    rf"|\brequires?[^\S\n]+(?:an?\s+)?(?:[\w.]+\s+){{0,3}}?{CLEARANCE_WORD}"
    # "MUST be clearable up to Top Secret": able to obtain one
    rf"|\b(?:must be|be|are|is)\s+clearable\b(?:[^.\n(]{{0,40}}{CLEARANCE_WORD})?"
    rf"|\bts\s*/\s*sci\b(?:\s+with\s+(?:full[- ]scope\s+|ci\s+)?poly(?:graph)?)?"
    # "US Citizen and with an Top Secret security clearance": the word "clearance" itself must be there
    rf"|\b(?:with|holding|possessing)\s+(?:an?\s+|active\s+|current\s+)+(?:[\w.]+\s+){{0,3}}?(?:security\s+)?clearance\b",
    re.I,
)
CLEARANCE_SOFT = re.compile(
    r"\b(?:preferred|a plus|nice to have|desired|desirable|bonus|advantage|may (?:be )?requir\w*|might requir\w*|"
    r"depending on|some (?:roles|positions|programs)|could requir\w*|if (?:required|applicable)|not required|"
    r"no clearance)\b",
    re.I,
)
# An aside in brackets ("(active Top Secret highly desired)") is about something extra, not the main requirement.
ASIDE = re.compile(r"\([^)]*\)")
CLEARANCE_PREF = re.compile(r"\b(?:preferred|a plus|nice to have|desired|desirable|bonus|advantage)\b", re.I)


def sponsorship(text: str, hint: str) -> tuple[str, str, str]:
    """'yes' / 'no' / 'unknown' for visa sponsorship, with the rule and quote."""
    h = (hint or "").strip().lower()
    if h and "estimate" not in h and "likely" not in h:
        if re.search(r"\b(?:ineligible|no|not|does not|doesn't|unavailable|none)\b", h):
            return "no", "sponsorship.hint.no", f"source label: {hint}"
        if re.search(r"\b(?:yes|offers?|available|sponsors?|eligible)\b", h):
            return "yes", "sponsorship.hint.yes", f"source label: {hint}"
    if not text:
        return "unknown", "", ""
    no = None
    for m in SPONSOR_NO.finditer(text):
        a, b = sentence(text, m.start(), m.end())
        if PARTIAL.search(text[a:b]) or EXPORT_LICENSE.match(text, m.end()):
            continue
        if re.search(r"\brequire\b", m.group(0), re.I) and not REQUIRE_CONTEXT.search(text[a:b]):
            continue  # "if you do not require sponsorship": no condition on this job
        no = m
        break
    yes = None
    for m in SPONSOR_YES.finditer(text):
        a, b = sentence(text, m.start(), m.end())
        if NEGATION_NEAR.search(text[max(a, m.start() - 40) : m.end()]):
            continue
        if PARTIAL.search(text[a:b]) or re.search(
            r"\bbut\b[^.\n]*\b(?:not|cannot|can't|unable)\b", text[m.end() : b], re.I
        ):
            continue  # "We sponsor visas, but not for entry-level roles": not this job's answer
        yes = m
        break
    if no and yes:
        return "unknown", "", ""  # "we sponsor visas, but not for every role"
    if no:
        return "no", "sponsorship.text.no", around(text, no.start(), no.end())
    if yes:
        return "yes", "sponsorship.text.yes", around(text, yes.start(), yes.end())
    return "unknown", "", ""


def citizenship(title: str, text: str, hint: str) -> tuple[str, str, str]:
    """'required' when the posting says the job needs U.S. citizenship (or U.S. person status), with rule and quote."""
    for src, s in (("title", title), ("text", text)):
        for m in CITIZEN.finditer(s or ""):
            a, b = sentence(s, m.start(), m.end())
            sent = s[a:b]
            if AGENCY.match(s, m.end()) or re.search(r"\buscis\b", sent, re.I):
                continue
            if CITIZEN_OR.search(s[m.end() : b]) and not EXPORT.search(sent):
                continue
            # an export-control rule is a legal condition, never a wish, wherever it sits
            if CLEARANCE_PREF.search(s[m.end() : b]) or (
                section(s, m.start()) == "preferred" and not EXPORT.search(sent)
            ):
                continue
            # an export-control clause ("U.S. person" status) is noted as such in the evidence
            rule = "citizenship.us_person" if EXPORT.search(sent) else f"citizenship.{src}"
            return "required", rule, around(s, m.start(), m.end())
    return "not_mentioned", "", ""


def clearance(title: str, text: str) -> tuple[str, str, str]:
    """'required' / 'preferred' / 'not_mentioned' for a security clearance, with rule and quote."""
    pref = None
    for src, s in (("title", title), ("text", text)):
        for m in CLEARANCE.finditer(s or ""):
            a, b = sentence(s, m.start(), m.end())
            sent = s[a:b]
            if re.search(r"\b(?:no|not|without)\b[^.\n]{0,20}" + CLEARANCE_WORD, sent, re.I) and not re.search(
                r"\bnot\b[^.\n]{0,15}\b(?:only|just)\b", sent, re.I
            ):
                continue
            outside = sent if s.rfind("(", a, m.start()) > s.rfind(")", a, m.start()) else ASIDE.sub(" ", sent)
            if CLEARANCE_PREF.search(outside) or section(s, m.start()) == "preferred":
                pref = pref or (src, s, m)
                continue
            if CLEARANCE_SOFT.search(outside):
                continue
            return "required", f"clearance.{src}.required", around(s, m.start(), m.end())
    if pref:
        src, s, m = pref
        return "preferred", f"clearance.{src}.preferred", around(s, m.start(), m.end())
    return "not_mentioned", "", ""
