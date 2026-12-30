"""Where the work happens: remote / hybrid / onsite, and the country and U.S. state from the location.

Workplace order: the source's remote field ('yes' / 'hybrid'; a remote label loses to text that states
only hybrid or only onsite), then the location and title ("Remote",
"Seattle (hybrid)", "Onsite"), then explicit wording in the text ("This role is hybrid", "#LI-Onsite",
"3 days a week in the office"). A source's remote='no' only rules out remote: it doesn't say onsite or
hybrid. Wording that names more than one mode ("remote or hybrid") stays unknown.
"""

from __future__ import annotations

import re

from appa.tags import world
from appa.tags.text import around, sentence
from appa.tags.world import COUNTRIES

STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "DC": "district of columbia", "FL": "florida", "GA": "georgia",
    "HI": "hawaii", "ID": "idaho", "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas",
    "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland", "MA": "massachusetts", "MI": "michigan",
    "MN": "minnesota", "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada",
    "NH": "new hampshire", "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina",
    "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania",
    "RI": "rhode island", "SC": "south carolina", "SD": "south dakota", "TN": "tennessee", "TX": "texas",
    "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west virginia",
    "WI": "wisconsin", "WY": "wyoming", "PR": "puerto rico",
}  # fmt: skip
STATE_BY_NAME = {v: k for k, v in STATES.items()}

# Big U.S. cities whose name alone is clear (no other well-known city of that name abroad).
CITIES = {
    "san francisco": "CA", "sf": "CA", "san jose": "CA", "los angeles": "CA", "san diego": "CA", "palo alto": "CA",
    "mountain view": "CA", "sunnyvale": "CA", "menlo park": "CA", "santa clara": "CA", "redwood city": "CA",
    "san mateo": "CA", "oakland": "CA", "berkeley": "CA", "irvine": "CA", "cupertino": "CA", "new york": "NY",
    "new york city": "NY", "nyc": "NY", "brooklyn": "NY", "manhattan": "NY", "seattle": "WA", "bellevue": "WA",
    "bronx": "NY", "the bronx": "NY",
    "redmond": "WA", "chicago": "IL", "austin": "TX", "houston": "TX", "dallas": "TX", "san antonio": "TX",
    "boston": "MA", "denver": "CO", "atlanta": "GA", "miami": "FL", "philadelphia": "PA", "pittsburgh": "PA",
    "phoenix": "AZ", "salt lake city": "UT", "minneapolis": "MN", "detroit": "MI", "nashville": "TN",
    "washington, d.c.": "DC", "washington d.c.": "DC", "washington dc": "DC",
}  # fmt: skip

# Big cities abroad. "IN - Jaipur" is India, not Indiana: a city here decides the country, and a two-letter
# code beside it is then not read as a U.S. state.
FOREIGN_CITIES = {
    "jaipur": "IN", "bangalore": "IN", "bengaluru": "IN", "hyderabad": "IN", "pune": "IN", "chennai": "IN",
    "mumbai": "IN", "new delhi": "IN", "delhi": "IN", "noida": "IN", "gurgaon": "IN", "gurugram": "IN",
    "kolkata": "IN", "ahmedabad": "IN", "kochi": "IN", "indore": "IN", "chandigarh": "IN", "coimbatore": "IN",
    "toronto": "CA", "vancouver": "CA", "montreal": "CA", "montréal": "CA", "ottawa": "CA", "calgary": "CA",
    "waterloo, on": "CA", "edmonton": "CA", "mississauga": "CA", "berlin": "DE", "munich": "DE",
    "münchen": "DE", "hamburg": "DE", "frankfurt": "DE", "cologne": "DE", "köln": "DE", "stuttgart": "DE",
    "medellín": "CO", "medellin": "CO", "bogotá": "CO", "bogota": "CO", "cali": "CO", "tbilisi": "GE",
    "dublin": "IE", "paris": "FR", "amsterdam": "NL", "madrid": "ES", "barcelona": "ES", "lisbon": "PT",
    "warsaw": "PL", "krakow": "PL", "kraków": "PL", "tel aviv": "IL", "sydney": "AU", "melbourne": "AU",
    "tokyo": "JP", "seoul": "KR", "são paulo": "BR", "sao paulo": "BR", "mexico city": "MX", "guadalajara": "MX",
    "buenos aires": "AR", "zurich": "CH", "zürich": "CH", "stockholm": "SE", "copenhagen": "DK",
    "london": "GB", "rome": "IT", "milan": "IT", "moscow": "RU", "prague": "CZ", "brussels": "BE", "oslo": "NO",
    "helsinki": "FI", "shanghai": "CN", "beijing": "CN", "shenzhen": "CN", "bangkok": "TH", "manila": "PH",
    "dubai": "AE", "budapest": "HU", "bucharest": "RO", "kuala lumpur": "MY", "jakarta": "ID", "taipei": "TW",
}  # fmt: skip
# Names that are also a U.S. state: read as the country when alone, as the state only next to "US".
AMBIGUOUS = {"georgia": "GE"}  # in a source's country field; in a location it's the state, unless beside Tbilisi
NOT_A_PLACE = re.compile(
    r"\b(?:remote|hybrid|on-?site|in-office|anywhere|worldwide|global|multiple locations|\d+ locations|various)\b", re.I
)

REMOTE = re.compile(r"\bremote\b|\bwork from home\b|\bwfh\b|\btelecommut\w*|\bhome[- ]based\b", re.I)
HYBRID = re.compile(r"\bhybrid\b", re.I)
ONSITE = re.compile(r"\bon-?site\b|\bin-office\b|\bin[- ]person\b", re.I)
REMOTE_FRIENDLY = re.compile(r"\bremote[\s-](?:friendly|flexible|eligible|optional)\b", re.I)
REMOTE_SENSING = re.compile(r"\bremote (?:sensing|pilot|operator|monitoring|access|support technician)\b", re.I)

# "3 days a week in the office" is hybrid; 5 days, or Monday through Friday, in the office is onsite.
DAYS_A_WEEK = re.compile(
    r"\b([1-5]|one|two|three|four|five)(?:\s*(?:-|to|or)\s*([1-5]|two|three|four|five))?\s*(?:\(\d\)\s*)?days?"
    r"\s*(?:a|per|/|each|every|of the)\s*week\b|\bmondays? (?:through|to|-) fridays?\b",
    re.I,
)
IN_OFFICE = re.compile(r"\boffices?\b|\bon-?site\b|\bin[- ]person\b|\bhq\b|\bheadquarters\b|\bcampus\b", re.I)
AT_HOME = re.compile(r"\btelework\w*|\btelecommut\w*|\bwork(?:ing)? from home\b|\bwfh\b|\bremote(?:ly)?\b", re.I)
# A company-wide list of work models ("two categories - On-site Flex and Virtual Flex"): it doesn't say
# which one this job is, so day counts in it don't count.
WORK_MODEL_LIST = re.compile(
    r"\b(?:variety of|several|different|two|three|multiple) (?:work(?:place)? |work location |working )?"
    r"(?:location )?(?:models|categories|options|arrangements)\b",
    re.I,
)
# Benefit lines ("Company shuttles ... to the office Monday to Friday") say nothing about this job's schedule.
BENEFIT = re.compile(
    r"\bshuttles?\b|\bcommut\w* (?:benefit|subsid\w*|stipend)|\btransit\b|\bparking\b|\bmeals?\b|\blunch(?:es)?\b|"
    r"\bsnacks?\b|\bgym\b|\bperks?\b|\bbenefits?\b|\breimburs\w*|\bstipend\b|\bcafeteria\b",
    re.I,
)
# "in one of our offices at least 25% of the time": a share of the time in the office.
OFFICE_SHARE = re.compile(r"\b(\d{1,3})\s*%\s+of (?:the |their |your )?(?:time|week|working time)\b", re.I)
# "On-Site, Monday-Thursday. REMOTE on Friday": some weekdays in the office, the rest at home.
DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri)(?:day)?s?"
SPLIT_WEEK = re.compile(
    rf"\b(?:on-?site|in[- ]office|in the office|in[- ]person)\b[^\n]{{0,15}}\b{DAY}\s*(?:-|–|to|through)\s*{DAY}\b"
    rf"[^\n]{{0,30}}\bremote(?:ly)?\b"
    rf"|\bremote(?:ly)?\b[^\n]{{0,15}}\b{DAY}(?:\s*(?:-|–|to|through|and)\s*{DAY})?\b[^\n]{{0,30}}"
    rf"\b(?:on-?site|in[- ]office|in the office|in[- ]person)\b",
    re.I,
)
# "a hybrid role at the intersection of software and battery science": a mix of disciplines, not of places.
NOT_A_MODE = re.compile(
    r"\s*(?:at the intersection|between|bridging|blending|combining|spanning|that (?:blends|combines|"
    r"spans|bridges|sits))",
    re.I,
)
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
# The label of a "Location: Hybrid" line.
LABEL = r"(?:location|work(?:place)?(?: type| model| arrangement| location)?|schedule|setting)"
HYBRID_TEXT = re.compile(
    r"#LI-Hybrid\b"
    r"|\b(?:this|the) (?:role|position|job|opportunity) is (?:a )?hybrid\b"
    r"|\bhybrid (?:role|position|work(?:ing)?(?: schedule| model| environment| arrangement)?|schedule|model|"
    r"arrangement|opportunity|in-office|basis|status)\b"
    rf"|^\W*{LABEL}\s*:\s*[^\n]{{0,40}}\bhybrid\b"
    r"|^\W*hybrid\s*(?::|-|–|\(|\bin\b|$)",
    re.I | re.M,
)
REMOTE_TEXT = re.compile(
    r"#LI-Remote\b"
    r"|\b(?:this|the) (?:role|position|job|opportunity) is (?:a )?(?:fully |100% )?remote\b(?! (?:or|and)\b)"
    r"|\b(?:this is|while this is) a (?:fully |100% )?remote (?:role|position|job|opportunity)\b"
    r"|\b(?:fully|100%|completely|entirely) remote (?:role|position|job|team|company|opportunity)\b"
    rf"|^\W*{LABEL}\s*:\s*(?:fully )?remote\b(?!\s*(?:or|/))",
    re.I | re.M,
)
ONSITE_TEXT = re.compile(
    r"#L[IL]-On-?site\b|\bLI#On-?site\b|^\W*on-?site\W*$"
    r"|\b(?:this|the) (?:role|position|job) is (?:an? )?(?:fully |100% )?(?:on-?site|in[- ]office|in[- ]person)\b"
    r"(?! (?:interview|onboarding|training|orientation))"
    r"|\b(?:fully|100%|entirely|completely) (?:on-?site|in[- ]person|in[- ]office)\b"
    rf"|^\W*{LABEL}\s*:\s*(?:on-?site|in[- ]office|in[- ]person)\b"
    r"|\b(?:not|isn't) (?:a )?(?:fully )?remote (?:role|position|job)\b|\bno remote (?:work|option)"
    # "This is not a remote or hybrid position", "not eligible for remote/hybrid work"
    r"|\b(?:not|isn't|never) (?:a |an |eligible for |available for |open to )?(?:remote|hybrid)\s*(?:or|/|and|,)\s*"
    r"(?:remote|hybrid)\b",
    re.I | re.M,
)
# A mode word with a "not" shortly before it in the same sentence ("not eligible for remote/hybrid work").
NEGATED = re.compile(r"\b(?:not|isn't|never|no)\b[^.\n]{0,40}$", re.I)
# Wording that offers a choice of modes: say nothing.
MODE_CHOICE = re.compile(
    r"\b(?:remote|hybrid|on-?site)\s*(?:or|/|and)\s*(?:remote|hybrid|on-?site|in[- ]office)\b", re.I
)


def _office_days(text: str) -> list[tuple[str, re.Match]]:
    """Modes from "N days a week" sentences: 1-4 days in the office (or at home) is hybrid, 5 is onsite."""
    out = []
    for m in DAYS_A_WEEK.finditer(text):
        a, b = sentence(text, m.start(), m.end())
        sent = text[a:b]
        if BENEFIT.search(sent):
            continue
        if m.group(1) is None:  # "Monday through Friday"
            if IN_OFFICE.search(sent) and not AT_HOME.search(sent):
                out.append(("onsite", m))
            continue
        hi = max(WORDS.get(g.lower(), 0) if not g.isdigit() else int(g) for g in m.groups() if g)
        if AT_HOME.search(sent) and not IN_OFFICE.search(sent):
            if hi <= 4:
                out.append(("hybrid", m))  # "Telecommuting permitted up to 2 days per week"
        elif IN_OFFICE.search(sent) and not AT_HOME.search(sent):
            out.append(("hybrid" if hi <= 4 else "onsite", m))
        elif IN_OFFICE.search(sent) and hi <= 4:
            out.append(("hybrid", m))  # "3 days in the office and 2 days remote"
    for m in OFFICE_SHARE.finditer(text):
        a, b = sentence(text, m.start(), m.end())
        if 0 < int(m.group(1)) < 100 and IN_OFFICE.search(text[a:b]) and not BENEFIT.search(text[a:b]):
            out.append(("hybrid", m))
    for m in SPLIT_WEEK.finditer(text):
        out.append(("hybrid", m))
    return out


def _text_modes(text: str) -> dict[str, re.Match]:
    """The work modes the text states, one match each."""
    found = {}
    for mode, pat in (("hybrid", HYBRID_TEXT), ("remote", REMOTE_TEXT), ("onsite", ONSITE_TEXT)):
        for m in pat.finditer(text):
            line_a = text.rfind("\n", 0, m.start()) + 1
            line_b = text.find("\n", m.end())
            line = text[line_a : line_b if line_b != -1 else len(text)]
            if mode == "hybrid" and NOT_A_MODE.match(text, m.end()):
                continue
            if mode in ("hybrid", "remote") and NEGATED.search(text[max(0, m.start() - 45) : m.start()]):
                continue
            if mode == "onsite" and SPLIT_WEEK.search(line):
                continue  # "On-Site, Monday-Thursday. REMOTE on Friday" is a split week
            found[mode] = m
            break
    if not WORK_MODEL_LIST.search(text):
        for mode, m in _office_days(text):
            found.setdefault(mode, m)
    return found


def workplace(title: str, location: str, text: str, hint: str) -> tuple[str, str, str]:
    """'remote' / 'hybrid' / 'onsite' / 'unknown', with the rule and quote."""
    h = (hint or "").strip().lower()
    head = f"{title} | {location}"
    if h in ("yes", "remote", "true"):
        # a remote label that the text contradicts ("a hybrid work model of 3 days in the office per week")
        found = _text_modes(text or "")
        if len(found) == 1 and set(found) <= {"hybrid", "onsite"} and not REMOTE.search(head):
            mode, m = next(iter(found.items()))
            return mode, f"workplace.hint.remote.text.{mode}", around(text, m.start(), m.end())
        return "remote", "workplace.hint.remote", f"source label: remote={hint}"
    if h == "hybrid":
        return "hybrid", "workplace.hint.hybrid", f"source label: remote={hint}"
    not_remote = h in ("no", "false", "onsite")
    if REMOTE_FRIENDLY.search(head) and text:
        # "Remote-Friendly" next to an office-attendance policy ("in the office 25% of the time") is hybrid
        found = _text_modes(text)
        if "hybrid" in found and "remote" not in found:
            m = found["hybrid"]
            return "hybrid", "workplace.text.hybrid", around(text, m.start(), m.end())
    if not MODE_CHOICE.search(head) and not REMOTE_SENSING.search(head):
        if HYBRID.search(head):
            return "hybrid", "workplace.location.hybrid", head.strip(" |")
        if ONSITE.search(location or "") and not REMOTE.search(head):
            return "onsite", "workplace.location.onsite", location
        if REMOTE.search(head) and not not_remote and not ONSITE.search(head):
            return "remote", "workplace.location.remote", head.strip(" |")
    if not text:
        return "unknown", "", ""
    found = _text_modes(text)
    if not_remote:
        found.pop("remote", None)
    if len(found) == 1:
        mode, m = next(iter(found.items()))
        return mode, f"workplace.text.{mode}", around(text, m.start(), m.end())
    if set(found) == {"hybrid", "onsite"}:
        # "On-site, 5 days a week at the start, then hybrid": the posting names both; say nothing
        return "unknown", "", ""
    return "unknown", "", ""


# "Olathe KS", "Atlanta GA USA", "Cambridge, MA USA": a city and state with no comma where one belongs.
CITY_STATE = re.compile(r"^(.+?),?\s+([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?(?:,?\s+(?:USA?|U\.S\.A?\.?))?$")
US_WORDS = re.compile(
    r"\b(?:US|USA|United States|United States of America)\b|\bU\.S\.(?:A\.)?|\bus[- ](?:remote|only|based)\b"
)
COUNTRY_LAST = re.compile(r"(?<!\bnew )\b(" + "|".join(re.escape(k) for k in COUNTRIES if len(k) > 3) + r")$")
_LONG = sorted((k for k in COUNTRIES if len(k) > 3 and COUNTRIES[k] != "US"), key=len, reverse=True)
COUNTRY_WORDS = re.compile(
    r"(?<![\w-])(?<!\bnew )(" + "|".join(re.escape(k) for k in _LONG) + r"|UK|UAE|KSA)(?![\w-])", re.I
)
_STATE_NAMES = sorted((n for n in STATE_BY_NAME if n not in ("georgia", "washington")), key=len, reverse=True)
STATE_WORDS = re.compile(r"\b(" + "|".join(_STATE_NAMES) + r")\b", re.I)
SEPARATORS = re.compile(r"\s*[()\[\]>:]\s*|\s*[-–—]\s+|(?<=[A-Za-z])-(?=[A-Z])|\s*\b(?:Remote|Hybrid) in\b\s*")
MODE_WORDS = re.compile(r"\b(?:fully |100% )?(?:remote|hybrid|on-?site|in-office|virtual|work from home)\b", re.I)
# Capitalised words in a location that are also a big city's name.
NOT_THE_CITY = {
    "sale", "toyota", "natal", "serra", "klein", "warder", "salta", "santos", "corona", "meads", "batman", "perm",
    "victoria", "surrey", "florence", "santa ana", "concord", "essen", "palma", "aurora", "columbia",
}  # fmt: skip


def _bits(part: str) -> tuple[str, list[str]]:
    """One location string with its separators made commas, and the pieces between them."""
    p = " ".join(SEPARATORS.sub(",", part).split()).strip(" ,")
    # "Lebanon, TN, 37090": the ZIP goes with the state. (In "Rue Saint-Honore, Paris (50132)" it is a shop's number.)
    p = re.sub(r"(?<=\b[A-Z]{2}),\s*(?=\d{5}(?:-\d{4})?\b)", " ", p)
    return p, [b.strip(" .") for b in re.split(r"[,|/]", p) if b.strip(" .")]


# A state's code beside a big city abroad that is really that country's own region: "Amsterdam, NH" is Noord-Holland.
_THEIR_REGIONS = {
    ("amsterdam", "NH"), ("madrid", "MD"), ("chennai", "TN"), ("barcelona", "CT"), ("cali", "VA"), ("bogota", "DC"),
    ("bogotá", "DC"), ("krakow", "MA"), ("kraków", "MA"), ("prague", "PR"), ("moscow", "MO"), ("indore", "MP"),
}  # fmt: skip


# The same for codes in the middle, before the code of a country that is also a state's: "Markham, ON, CA".
_REGION_CODES = {
    "CA": set("ON QC BC AB MB SK NS NB NL PE".split()),
    "DE": set("BW BY BE HB HH HE MV NI NW RP SL SN ST SH TH".split()),
    "IN": set("MH KA TS TG HR UP GJ WB DL KL RJ PB AP".split()),
}
# English and Scottish counties, which are also the names of small U.S. towns.
_COUNTIES = set("essex kent somerset fife norfolk suffolk devon cornwall dorset cumbria wiltshire middlesex".split())


def _namesake(bits: list[str]) -> str | None:
    """The state of a U.S. town that has a country's name ("Lebanon, Pennsylvania", "PA - Lebanon", "Jamaica, Queens,
    NY"), or None."""
    bits = [b for b in bits if COUNTRIES.get(b.lower()) != "US"]
    lands = {COUNTRIES[b.lower()] for b in bits if b.lower() in COUNTRIES}
    if len(bits) < 2 or not lands:
        return None
    last = bits[-1].lower()
    if last in STATE_BY_NAME and last not in ("georgia", "washington"):
        return STATE_BY_NAME[last]
    if any(REMOTE.search(b) for b in bits):
        return None  # "Remote - Brazil, IN": more likely Brazil and India
    for code, others in ((bits[-1], bits[:-1]), (bits[0], bits[1:])):
        if code not in STATES or code in lands:
            continue  # "IN - India"
        towns = [c for b in others if (c := world.city(b))]
        if any(code in c.states and c.country not in lands for c in towns):
            return code
    return None


def doubtful(part: str) -> bool:
    """Whether a place is only the name of a U.S. town that has a namesake abroad, which a list of foreign cities may
    mean: "Derby; London; Warwick" is England, not Rhode Island. "Boulder; Berlin" is still Colorado."""
    c, low = world.city(part), part.strip().lower()
    return bool(c and c.namesake and not c.big and low not in CITIES and low not in STATE_BY_NAME)


def code_first(location: str) -> bool:
    """Whether a location starts with DE and then names no town in Delaware: "DE - Oberlahr" is more likely Germany."""
    _, bits = _bits(location or "")
    towns = [c for b in bits[1:] if (c := world.city(b))]
    return len(bits) > 1 and bits[0] == "DE" and not any("DE" in c.states for c in towns)


def _one_place(part: str) -> tuple[str | None, str | None]:
    """The (country, state) one location string names, or (None, None) when it isn't clear."""
    p, bits = _bits(part)
    if not p:
        return None, None
    low = p.lower()
    if low in CITIES:
        return "US", CITIES[low]
    if m := CITY_STATE.match(p):  # "Olathe KS", but also "Mexico, MO", "Melbourne, FL" and "Darmstadt, DE"
        name, st = m.group(1).strip(" ,"), m.group(2)
        c = world.city(name)
        if c and st in STATES and st in c.states:
            return "US", st
        if c and c.country == st and not c.states:
            return st, None  # Germany, not Delaware
        if st in STATES and name.lower() in COUNTRIES and COUNTRIES[name.lower()] != "US":
            return "US", st  # "Jamaica, NY": a country's name before a state is a U.S. town
        if st in STATES and FOREIGN_CITIES.get(name.lower(), st) != st and (name.lower(), st) not in _THEIR_REGIONS:
            return "US", st  # "Berlin, CT"
    if len(bits) == 2 and bits[0] in STATES and (c := world.city(bits[1])) and c.country == bits[0]:
        return bits[0], None  # "ID - Jakarta"
    if st := _namesake(bits):
        return "US", st
    if len(bits) > 2 and bits[-2] in _REGION_CODES.get(bits[-1], ()):
        return bits[-1], None
    if len(bits) == 2 and bits[1].lower() in _COUNTIES and not _state(bits[0]):
        if (c := world.city(bits[0])) and c.country != "US":
            return "GB", None  # "Harlow, Essex", but not "VA - Norfolk" or "Main Hospital - Norfolk"
    country, state = _by_the_bits(bits, low)
    return (country, state) if country or state else _by_words(p, bits)


def _by_the_bits(bits: list[str], low: str) -> tuple[str | None, str | None]:
    """The place its comma-separated pieces spell out: countries, U.S. states and well-known cities."""
    country, state = None, None
    for b in bits:  # "CA-Quebec-Mirabel" is in Canada, but "Ontario, CA" is a town in California
        c = world.REGIONS.get(b.lower())
        if c in bits and not ((town := world.city(b)) and c in town.states):
            return c, None
    for b in bits:
        bl = b.lower()
        if bl in COUNTRIES:
            c = COUNTRIES[bl]
            if country and country != c:
                return None, None
            country = c
    if not country:
        # "Hyderabad Telangana India": a country name at the very end
        m = COUNTRY_LAST.search(low)
        if m:
            country = COUNTRIES[m.group(1)]
    here = {st for b in bits if (st := b if b in STATES else STATE_BY_NAME.get(b.lower()))}
    for i, b in enumerate(bits if country in (None, "US") else ()):
        # "Athens, Georgia", "Dublin, Dublin GA": a city of that name is in the state beside it
        if b.lower() in STATE_BY_NAME or (i and b.lower() in world.REGIONS):  # "Toronto, Ontario, CA"
            continue
        c = world.city(b)
        if c and len(near := here & c.states) == 1:
            return "US", next(iter(near))
    abroad = {FOREIGN_CITIES[b.lower()] for b in bits if b.lower() in FOREIGN_CITIES}
    if abroad:
        if len(abroad) > 1 or (country and country not in abroad):
            return None, None
        return next(iter(abroad)), None
    for i, b in enumerate(bits):
        bl = b.lower()
        code = None
        m = re.fullmatch(r"([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?", b)
        if m and m.group(1) in STATES and country in (None, "US"):
            code = m.group(1)
        elif bl == "georgia" and any((c := world.city(x)) and c.country == "GE" for x in bits):
            return "GE", None
        elif bl in STATE_BY_NAME:
            if bl == "washington" and i == 0 and len(bits) > 1:
                continue  # "Washington, District of Columbia": the first word is the city
            code = STATE_BY_NAME[bl]
        elif bl in CITIES and country in (None, "US") and not any(x in world.CODES for x in bits):
            code = CITIES[bl]  # ("Sainte-Anne-de-Bellevue, QC" isn't Bellevue, Washington)
        if code:
            if state and state != code:
                return country, None
            state = code
    if state and country in (None, "US"):
        return "US", state
    return country, None


def _by_words(p: str, bits: list[str]) -> tuple[str | None, str | None]:
    """The place a string names in some looser way ("US TX CCRF Trucks", "India Office", "Tampa", "Bloom Austin
    HQ"), or (None, None). Asked only when its pieces don't spell a place out."""
    bits = [b for x in bits if (b := MODE_WORDS.sub("", x).strip(" .,-"))]
    abroad = {_country_word(m) for m in COUNTRY_WORDS.finditer(p)}
    if (first := re.match(r"([A-Z]{2,3})\s+[A-Z]", p)) and first.group(1) in world.CODES:
        abroad.add(world.CODES[first.group(1)])  # "GB East Kilbride"
    if US_WORDS.search(p):
        if abroad:
            return None, None  # "Remote (United States | Canada)": places() reads each one
        state = next((t for t in re.findall(r"\b[A-Z]{2}\b", p) if t in STATES), None)
        named = STATE_WORDS.search(p)
        return "US", state or (STATE_BY_NAME[named.group(1).lower()] if named else None)
    if len(abroad) == 1:
        return next(iter(abroad)), None
    if abroad:
        return None, None
    states = [b for b in bits if b in STATES]
    if states and len(states) == len(bits):
        return "US", states[0] if len(states) == 1 else None  # "IL, MO, KS": several states
    regions = {world.REGIONS[b.lower()] for b in bits if b.lower() in world.REGIONS}
    if len(bits) > 1 and "victoria" in (b.lower() for b in bits[1:]):
        regions.add("AU")
    codes = {world.CODES[b] for b in bits if b in world.CODES} if len(bits) > 1 else set()
    known = [c for b in bits if not (len(b) <= 3 and b.isupper()) and (c := world.city(b)) and c.country]
    where = regions | codes or {c.country for c in known}  # "Waterloo, Ontario" isn't Waterloo, Iowa
    if len(where) == 1:
        country = next(iter(where))
        named = {c.state for c in known if c.state and c.country == country}
        return country, next(iter(named)) if country == "US" and len(named) == 1 else None
    if where:
        return None, None
    if named := STATE_WORDS.search(p):
        return "US", STATE_BY_NAME[named.group(1).lower()]  # "Madison Wisconsin", "Alabama Remote"
    cities = [m.group(1) for m in world.big_cities().finditer(p)]
    cities = [c for c in cities if c[0].isupper() and c.lower() not in NOT_THE_CITY]
    # "Hamilton Medical Center": a city abroad with an American namesake proves nothing inside other words
    found = {(c.country, c.state) for name in cities if (c := world.city(name)) and (c.country == "US" or not c.states)}
    return next(iter(found)) if len(found) == 1 else (None, None)


def _country_word(m: re.Match) -> str:
    """The country a COUNTRY_WORDS match names."""
    return COUNTRIES[m.group(1).lower()]


# A country the title or text names for the job: "Remote — Canada", "Location: Canada", "(New graduates: Canada)".
TEXT_COUNTRY = re.compile(
    r"\bremote\s*(?:—|–|-|:|,|\()\s*([A-Za-z][A-Za-z .]{1,30}?)\s*(?=[)\n,;|/]|$)"
    r"|^\W*location\s*:\s*([A-Za-z][A-Za-z .]{1,30}?)\s*$",
    re.I | re.M,
)
TITLE_COUNTRY = re.compile(r"\b(" + "|".join(re.escape(k) for k in COUNTRIES if len(k) > 3) + r")\b", re.I)


def named_countries(title: str, text: str, location: str = "") -> set[str]:
    """The countries the title (by name) or a "Remote — X" / "Location: X" line names for the job. A name the
    location has too is no contradiction of it ("Holland, MI" and "Banker (Holland, MI)")."""
    names = {m.group(1).lower() for m in TITLE_COUNTRY.finditer(title or "")}
    names |= {(m.group(1) or m.group(2) or "").strip(" .").lower() for m in TEXT_COUNTRY.finditer(text or "")}
    here = set(re.findall(r"[^\W\d_]+", (location or "").lower()))
    return {COUNTRIES[n] for n in names if n in COUNTRIES and not set(n.split()) <= here}


def country_region(location: str, hint: str, title: str = "", text: str = "") -> tuple[str | None, str | None, str]:
    """The ISO country and U.S. state of the job when the location (or the source's field) is clear.

    When the title or text names a different country ("Remote — Canada" against a U.S. location), the
    posting contradicts itself, so no country is given.
    """
    country, region, where = _country_region(location, hint)
    if country:
        named = named_countries(title, text, location)
        if named and country not in named:
            return None, None, ""
    return country, region, where


# "San Francisco, CA, New York, NY", "Austin TX, London UK": each city goes with the state after it.
STATE_THEN_MORE = re.compile(r"(?<=[a-z,] )([A-Z]{2}),\s+(?=[A-Z][a-z])")


def _abroad_after(m: re.Match) -> bool:
    """Whether the code a STATE_THEN_MORE match found is a region of the country named after it: the WA of "Perth, WA,
    Australia"."""
    city, land = world.city(re.split(r"[,;]", m.string[: m.start()].rstrip(" ,"))[-1]), m.string[m.end() :]
    land = COUNTRIES.get(re.split(r"[,;]", land)[0].strip().lower())
    return land not in (None, "US") and (not city or city.country == land or m.group(1) not in city.states)


def _city_list(part: str) -> list[str]:
    """The cities of "London, New York" or "London/New York +1", or the part itself when it isn't just a list."""
    bits = [b for x in re.split(r"[,/]", re.sub(r"\s*\+\d+\s*$", "", part)) if (b := x.strip())]
    return bits if len(bits) > 1 and all(b.lower() in CITIES or b.lower() in FOREIGN_CITIES for b in bits) else [part]


def _parts(location: str) -> list[str]:
    """The separate places a location lists ("SF, CA; New York, NY" is two)."""
    text = location or ""
    if "|" in text and "," in text:  # "San Francisco, CA | New York City, NY", but not "Chicago | IL"
        text = text.replace("|", ";")
    if len([m for m in STATE_THEN_MORE.finditer(text) if m.group(1) in STATES]) >= 1:
        text = STATE_THEN_MORE.sub(
            lambda m: m.group(1) + ("; " if m.group(1) in STATES and not _abroad_after(m) else ", "), text
        )
    parts = re.split(r";|\n|\s+or\s+|\s+OR\s+(?=[A-Z][a-z])|\s+&\s+|\s+/\s+|\s+·\s+", text)
    return [city for x in parts if x.strip() for city in _city_list(x)]


def _hint_country(hint: str) -> str | None:
    """The one country the source's own country field names, or None."""
    hints = [x for x in re.split(r"[,;]", hint or "") if x.strip()]
    if len(hints) != 1:
        return None
    h = hints[0].strip()
    code = h.upper() if re.fullmatch(r"[A-Za-z]{2}", h) else None
    if code and code not in world.ISO:
        return "US" if code in STATES else None  # "NV": the source put the state there
    return COUNTRIES.get(h.lower()) or AMBIGUOUS.get(h.lower()) or code


# Countries whose code is also a state's, and that post far more jobs than a source mistakes one for the other.
_LIKELY = {"CA", "DE", "IN", "IL", "CO", "ID", "AR"}


def source_country(location: str, hint: str) -> str | None:
    """The country the source's own field names, or None. A code that is also a state's ("PA" is Panama) is read as
    the state when the location ends in it too and nothing there is in that country."""
    c = _hint_country(hint)
    if c not in STATES or c == "PR":
        return c
    for part in _parts(location):
        _, bits = _bits(part)
        if c not in bits:
            continue
        rest = [b for b in bits if b != c]
        if any(c in (world.REGIONS.get(b.lower()), COUNTRIES.get(b.lower()), world.CODES.get(b)) for b in rest):
            return c  # "Windsor, ON, CA"
        known = [k for b in rest if (k := world.city(b))]
        if any(k.country == "US" and c in k.states for k in known):
            return "US"  # "San Jose, CA"
        if c not in _LIKELY and not any(k.country == c for k in known):
            return "US"  # "Tobyhanna Army Depot, PA"
    return c


def _country_region(location: str, hint: str) -> tuple[str | None, str | None, str]:
    """The ISO country and U.S. state from the location and the source's country field alone."""
    places = _parts(location)
    found = [_one_place(x) for x in places if not NOT_A_PLACE.fullmatch(x.strip(" ,()-"))]
    found = [f for f in found if f != (None, None)]
    countries = {c for c, _ in found if c}
    states = {s for _, s in found if s}
    hint_c = source_country(location, hint)
    if hint_c and hint_c != "US" and "US" in countries and len(found) > 1:
        return None, None, ""  # the source names the first of several places, and one is in the U.S.
    if hint_c and countries and countries != {hint_c}:
        return hint_c, None, f"source label: {hint}"  # the location and the source disagree: trust the source
    if len(countries) > 1:
        return None, None, ""  # several countries
    country = hint_c or (next(iter(countries)) if countries else None)
    # one state, named by every place (a place with no state means the job isn't in one state)
    region = None
    # "San Mateo, CA / Remote (US)": a remote option with no state means the job isn't tied to the state
    remote_too = any(REMOTE.search(x) and not _one_place(x)[1] for x in places)
    if len(states) == 1 and all(s for _, s in found) and country in (None, "US") and not remote_too:
        region = next(iter(states))
        country = "US"
    return country, region, location or f"source label: {hint}"


# The same city written another way: one name, so a filter finds them all.
CITY_NAMES = {
    "nyc": "New York", "new york city": "New York", "manhattan": "New York", "sf": "San Francisco",
    "bangalore": "Bengaluru", "gurgaon": "Gurugram", "münchen": "Munich", "köln": "Cologne", "montréal": "Montreal",
    "medellin": "Medellín", "bogota": "Bogotá", "sao paulo": "São Paulo", "zurich": "Zürich", "krakow": "Kraków",
    "washington d.c.": "Washington", "washington dc": "Washington", "washington, d.c.": "Washington",
}  # fmt: skip
# Words for a part of the world, never a city.
AREA_WORDS = re.compile(
    r"\b(?:emea|apac|latam|amer|americas|europe|asia|africa|north america|south america|middle east|nordics|"
    r"dach|benelux|region|nationwide|statewide)\b",
    re.I,
)
_CITY = re.compile(r"[^\W\d_][^\W\d_ .'’-]*(?:[ .'’-]+[^\W\d_]+)*\.?")


METRO = re.compile(r"^(?:greater )?(.+?)(?: metropolitan| metro) area$|^greater (.+?)(?: area)?$", re.I)


def _named(text: str) -> str:
    """A city name as it should show: "SEATTLE" and "seattle" become "Seattle"; "McLean" stays."""
    if m := METRO.match(text):  # "New York City Metropolitan Area"
        text = m.group(1) or m.group(2)
    return CITY_NAMES.get(text.lower()) or (text.title() if text.islower() or text.isupper() else text)


def _state(bit: str) -> str | None:
    """The U.S. state a piece of a location names, by code (with or without a ZIP) or name, or None."""
    code = re.match(r"[A-Z]{2}(?=$| \d{5})", bit)
    return code.group() if code and code.group() in STATES else STATE_BY_NAME.get(bit.lower())


def _is_area(bit: str) -> bool:
    """True when a piece of a location is a country or U.S. state (by name or code), not a city."""
    b = bit.lower()
    return b in COUNTRIES or b in AMBIGUOUS or b in STATE_BY_NAME or bool(re.fullmatch(r"[A-Z]{2}", bit))


def _city(part: str, state: str | None, hinted: bool = False) -> str | None:
    """The city one place names ("Mountain View" in "Mountain View, CA, US"), or None when it names only a
    state or country, or isn't a place ("Remote - US"). `hinted`: the source's own field gave the country,
    so a lone name ("London") is the city."""
    p = " ".join(re.sub(r"\s*[()]\s*|\s+-\s+|(?<=\b[A-Z]{2})-(?=[A-Z])", ",", part).split()).strip(" ,")
    low = p.lower()
    if low in CITY_NAMES:
        return CITY_NAMES[low]
    if low in CITIES or low in FOREIGN_CITIES:
        return p.title() if p.islower() or p.isupper() else p
    bits = [b.strip(" .") for b in re.split(r"[,|]", p) if b.strip(" .")]
    # "Hybrid - Chicago, IL", "Remote (EMEA)": drop what isn't a place
    bits = [b for b in bits if not (NOT_A_PLACE.search(b) or REMOTE.search(b) or AREA_WORDS.search(b))]
    if len(bits) > 1 and state and COUNTRIES.get(bits[0].lower(), "US") != "US" and _state(bits[1]) == state:
        return _named(bits[0])  # "Malta, New York"
    known = [b for b in bits if b.lower() in FOREIGN_CITIES or b.lower() in CITIES or b.lower() in CITY_NAMES]
    if len(known) == 1:  # "IN - Jaipur": the known city, wherever it is
        return _named(known[0])
    if not bits:
        return None
    if len(bits) >= 2 and all(_is_area(b) for b in bits[:-1]) and not _is_area(bits[-1]):
        bits = [bits[-1], *bits[:-1]]  # "US-CA-San Jose" (Workday): the city comes last
    if len(bits) < 2:
        one = bits[0]
        if hinted and not _is_area(one) and not NOT_A_PLACE.search(one) and _CITY.fullmatch(one) and len(one) <= 40:
            return _named(one)
        return None  # one word that isn't a known city: "Hybrid", "Texas", "EMEA"
    first, rest = bits[0], [b.lower() for b in bits[1:]]
    fl = first.lower()
    if fl in CITY_NAMES:
        return CITY_NAMES[fl]
    town = state and COUNTRIES.get(fl) != "US" and _state(bits[1]) == state  # "Holland, MI"
    if NOT_A_PLACE.search(first) or REMOTE.search(first) or ((fl in COUNTRIES or fl in AMBIGUOUS) and not town):
        return None
    if re.fullmatch(r"[A-Z]{2}", first):
        return None  # a state or country code
    if fl in STATE_BY_NAME:
        # "New York, NY" and "Washington, DC" are cities; "California, United States" is only a state
        if not any(r in STATE_BY_NAME or r.upper() in STATES for r in rest):
            return None
    if not _CITY.fullmatch(first) or len(first) > 40:
        return None
    if not (state or hinted or any(r in COUNTRIES or r.upper() in STATES or r in STATE_BY_NAME for r in rest)):
        return None  # "Platform Team, Engineering": nothing says this is a place
    return _named(first)


def places(location: str, hint: str, title: str = "", text: str = "") -> tuple[str, ...]:
    """Every place a job is in, for the location filter: countries ("US"), U.S. states ("US-NY") and cities
    ("US-NY/New York", "GB/London"). A job listed in two cities is in both. Places in a country the source's
    own field, the title or the text contradicts are left out, as country_region() does."""
    out: set[str] = set()
    country, region, _ = country_region(location, hint, title, text)
    if country:
        out.add(country)
        if region:
            out.add(f"{country}-{region}")
    hinted = source_country(location, hint)
    allowed = {hinted} - {None} or named_countries(title, text, location)
    named = {"US?" if (c := _one_place(part)[0]) == "US" and doubtful(part) else c for part in _parts(location)}
    foreign = hinted != "US" and "US" not in named and bool(named - {None, "US?"})
    for part in _parts(location):
        if NOT_A_PLACE.fullmatch(part.strip(" ,()-")):
            continue
        c, s = _one_place(part)
        if c == "US" and foreign and doubtful(part):
            continue
        if not c and hinted and not s:
            c = hinted  # "London" from a source whose own field says United Kingdom
        if not c or (allowed and c not in allowed and not (s and len(_parts(location)) > 1)):
            continue  # (a U.S. city in a list of places counts, whatever the source's field says of the first)
        out.add(c)
        if s:
            out.add(f"{c}-{s}")
        city = _city(part, s, hinted == c)
        if city:
            out.add(f"{c}-{s}/{city}" if s else f"{c}/{city}")
    return tuple(sorted(out))
