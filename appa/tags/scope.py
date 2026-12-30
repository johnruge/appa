"""Which jobs appa keeps: jobs in the U.S. for people starting out.

`level_fits()` keeps new-grad, entry-level and intern jobs, and the ones that mix levels or don't say; a job that
is only mid or senior is left out. `where()` says whether the job is in the U.S., from the strongest sign down:
the source's own country, the location, the title and the lines of the text that say where the job is, then what
the text takes for granted (a 401(k), pay in pounds), then where the employer's other jobs are. A job that only
says "Remote" stays unless something says it's abroad. Any other job must show it is in the U.S.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Literal, NamedTuple

from appa.tags import Tags, place, world

# Bump when a rule here, or a level or place rule, would now keep jobs that were left out before: they are looked
# at again on the next read of their board.
VERSION = 1

LEVELS = ("new_grad", "entry", "intern", "unconfirmed", "mixed")


class Where(NamedTuple):
    """Whether a job is in the U.S., and the rule that said so."""

    side: Literal["us", "abroad", "remote", "unknown"]  # "remote": only says it's remote, nothing says where
    rule: str
    sure: bool = True  # False: worked out from hints; the posting's own page should be asked first, if it says


class Board(NamedTuple):
    """How many of a board's jobs name a place in the U.S. and how many only places abroad, at its last read."""

    us: int = 0
    abroad: int = 0


NO_BOARD = Board()

# A location that is only about how the work is done, or that is open to anywhere.
ANYWHERE = re.compile(
    r"\b(?:fully |100% |permanent(?:ly)? )?(?:remote(?:ly)?|virtual(?:ly)?|telecommut\w+|telework|work from home|wfh|"
    r"work from anywhere|home[- ]?(?:based|office)?|distributed|anywhere|world ?wide|global(?:ly)?|international|"
    r"earth|flexible|any location|friendly|first|optional|only|jobs?|roles?|position|locations?|office|based|in|the|"
    r"or|and|n/?a|none|tbd|field|travel)\b|[^\w]+",
    re.I,
)
ONLY_REMOTE = re.compile(
    r"\b(?:remote|virtual|telecommut|telework|work from|wfh|home|distributed|anywhere|world ?wide)", re.I
)
# Parts of the world that leave the U.S. out, and ones that take it in.
ABROAD_AREAS = re.compile(
    r"\b(?:EMEA|APAC|LATAM|EU|EEA|MENA|ANZ|UKI|GCC|DACH|CEE|SEA|Europe(?:an)?|Asia|Asia[- ]Pacific|Africa|Oceania|"
    r"Latin America|South America|Central America|Middle East|Nordics?|Scandinavia|Benelux|Balkans|Iberia|"
    r"Caribbean|Baltics?|Southeast Asia|Western Europe|Eastern Europe)\b"
)
US_AREAS = re.compile(
    r"\b(?:(?<!Latin )(?<!South )(?<!Central )Americas?|North (?:&|and) South America|"
    r"AMER|NAM|NAMER|North America|Nationwide|Pacific Time|Eastern Time|Central Time|Mountain Time|"
    r"PST|EST|CST|MST|[EPCM]T time ?zones?|U\.?S\.? (?:citizens?|residents?|based)|Midwest|West Coast|East Coast|"
    r"New England|Mid-?Atlantic|Bay Area|Tri-?State)\b"
)
# "Location: Austin, TX", "Available Locations: London | Lisbon": lines of the text that say where the job is.
PLACE_LINE = re.compile(
    r"^\W*(?:(?:job|work|office|available|primary|position|role|hiring|base) )?(?:location(?:\(s\)|s)?|based in|office)"
    r"\s*[:\-–]\s*([^\n]{2,160})$",
    re.I | re.M,
)
# What a posting takes for granted about where its reader lives.
US_SIGNS = re.compile(
    r"\b401 ?\(?k\)?|\bE-?Verify\b|\bprotected veterans?\b|\bveteran status\b|\bFMLA\b|\bFLSA\b|\bEEOC?\b|"
    r"\bAmericans with Disabilities Act\b|\bauthorized to work in the (?:U\.?S|United States)|\bI-9\b|\bW-?2\b|"
    r"\bHIPAA\b|\bFair Chance\b|\bNCLEX\b|\bGED\b|\bhigh school diploma\b|\bU\.S\. (?:person|citizen)|"
    r"\b(?:based|located|live|reside|residing|work(?:ing)?|anywhere|remote(?:ly)?) (?:in|within|from) (?:the )?"
    r"(?:continental |contiguous )?(?:U\.?S\.?A?\b|United States)|\bfederal, state,? (?:and|or) local\b|"
    r"\bstate of (?:California|New York|Colorado|Washington)\b",
    re.I,
)
# The ones a U.S. company also puts under its jobs abroad ("Sales Associate, Gstaad").
BOILERPLATE = re.compile(r"protected veterans?|veteran status|EEOC?", re.I)
ABROAD_SIGNS = re.compile(
    r"[£₹]\s?\d|\b(?:GBP|INR|CAD|AUD|NZD|SGD|PLN|BRL|MXN|ZAR|AED|HKD|JPY)\b\s?[\d$]|[\d$]\s?(?:GBP|INR|CAD|AUD|NZD|SGD|PLN|"
    r"BRL|MXN|ZAR|AED|HKD)\b|\bC\$\s?\d|\bA\$\s?\d|\b\d+(?:\.\d+)?\s?(?:LPA|lakhs?|crores?)\b|"
    r"\bright to work in the UK\b|\bUK (?:residents?|based)\b|\bbank holidays\b|\bCanadian experience\b|"
    r"\b(?:based|located|live|reside|residing|work(?:ing)?) (?:in|within|from) (?:the )?(?:UK|United Kingdom|Canada|"
    r"India|EU|Europe|Germany|Poland|Spain|Portugal|France|Brazil|Mexico|Colombia|Argentina|Philippines|LATAM|"
    r"Latin America|Australia|Singapore|Ireland|Netherlands|Israel|Japan)\b|\b\d{2} ?k?€|€ ?\d"
)
# Common words of languages a U.S. posting is rarely written in.
_FOREIGN_WORDS = re.compile(
    r"\b(?:und|für|wir|nicht|oder|eine[rnms]?|mit|dein|deine|ihre?|pour|vous|nous|avec|dans|votre|notre|sur|para|con|"
    r"una|los|las|del|por|você|nossa|com|uma|não|experiencia|empresa|het|een|voor|wij|jij|bij|och|att|för|som|"
    r"oraz|jest|dla|praca|della|sono|nella|gli|vi|och|og|til|med)\b",
    re.I,
)
_ENGLISH_WORDS = re.compile(r"\b(?:the|and|you|with|for|our|will|are|your|work|this|that|have|team)\b", re.I)


def level_fits(tags: Tags) -> bool:
    """Whether the job is open to someone starting out, or doesn't say (`levels` is empty when nothing read it)."""
    return not tags.levels or any(lv in LEVELS for lv in tags.levels)


US = {"US", "PR", "GU", "VI", "AS", "MP"}  # with its territories


def _side(country: str) -> str:
    """'us' or 'abroad' for an ISO code."""
    return "us" if country in US else "abroad"


@lru_cache(maxsize=20_000)
def _sides(location: str) -> frozenset[str]:
    """The sides of the border a list of places names. A place in the U.S. counts even when the text around it
    can't be split cleanly ("London, Montreal, New York, Singapore")."""
    out = set()
    for part in place._parts(location):
        country, _ = place._one_place(part)
        if country:
            out.add("us?" if country in US and place.doubtful(part) else _side(country))
            bits = {re.sub(r"\s*\+\d+$", "", b).lower() for b in place._bits(part)[1]}
            if bits & place.CITIES.keys() and bits & (place.FOREIGN_CITIES.keys() | {"singapore", "hong kong"}):
                out.add("us")  # "London, SEA, New York", but not "San Jose, Costa Rica"
        elif not place.NOT_A_PLACE.fullmatch(part.strip(" ,()-")):
            out |= {_side(c) for b in place._bits(part)[1] if (c := place._one_place(b)[0])}
    if "us?" in out:  # "Derby; London; Warwick" is England, not Rhode Island
        out.discard("us?")
        if "abroad" not in out:
            out.add("us")
    if out == {"abroad"} and any(place._one_place(b)[0] == "US" for b in _state_bits(location)):
        out.add("us")  # "Austin TX, Chicago IL, London UK"
    return frozenset(out)


def side_of(location: str, country: str = "") -> str | None:
    """'us' or 'abroad' when the source's country field or the location says so, else None (used to count where a
    board's jobs are)."""
    codes = _codes(country, location)
    sides = {_side(c) for c in codes} | (set() if codes else _sides(location))
    return "us" if "us" in sides else "abroad" if sides else None


def _codes(country: str, location: str) -> set[str]:
    """The ISO codes a source's country field names."""
    return {c for x in re.split(r"[,;|]", country or "") if (c := place.source_country(location, x))}


def _surely_us(location: str, codes: set[str]) -> bool:
    """Whether the location names a place in the U.S. even though the source's own field says only `codes`, all of
    them abroad. "Boston" from a source that says GB isn't ours, nor is "Bremen (DE)"; "London; Austin, TX" is."""
    if _state_bits(location):
        return True
    parts = place._parts(location)
    for part in parts:
        if place._one_place(part)[0] not in US:
            continue
        if place.US_WORDS.search(part):
            return True
        _, bits = place._bits(part)
        states = {st for b in bits if (st := place._state(b))} - codes
        if "GE" in codes:
            states.discard("GA")
        cities = [c for b in bits if (c := world.city(b))]
        if states and (any(states & c.states for c in cities) or not any(c.country in codes for c in cities)):
            return True  # "Vancouver, WA", but not "Cagliari (CA)" from Italy
        if (len(parts) > 1 or len(bits) > 3) and any(b.lower() in place.CITIES for b in bits):
            return True  # the source names the first of several places
    return False


def _state_bits(location: str) -> list[str]:
    """The pieces of a location that end in a U.S. state's code ("Austin TX")."""
    bits = re.split(r"[,;|/]", location or "")
    return [b.strip() for b in bits if (m := re.search(r"\s([A-Z]{2})$", b.strip())) and m.group(1) in place.STATES]


def _foreign_script(text: str) -> bool:
    """Whether most of the letters aren't Latin ones ("東京都中央区")."""
    letters = [c for c in text or "" if c.isalpha()]
    return len(letters) >= 2 and sum("LATIN" not in unicodedata.name(c, "") for c in letters) > len(letters) / 2


def _foreign_language(text: str) -> bool:
    """Whether the posting is written in another European language."""
    head = (text or "")[:4000]
    foreign, english = len(_FOREIGN_WORDS.findall(head)), len(_ENGLISH_WORDS.findall(head))
    return foreign >= 8 and foreign > 2 * english


def _named(text: str) -> set[str]:
    """The sides a title names in words: countries, and parts of the world."""
    out = {_side(world.COUNTRIES[m.group(1).lower()]) for m in place.COUNTRY_WORDS.finditer(text or "")}
    if place.US_WORDS.search(text or "") or US_AREAS.search(text or ""):
        out.add("us")
    if ABROAD_AREAS.search(text or ""):
        out.add("abroad")
    return out


def _spelled_out(location: str) -> bool:
    """Whether a place abroad is named plainly: its country, its region, or a well-known city with no namesake
    here. "Exeter House" and "Naples" aren't: the first may be a building, the second is in Florida too."""
    if place.COUNTRY_WORDS.search(location or ""):
        return True
    for part in place._parts(location):
        for b in place._bits(part)[1]:
            low = b.lower()
            if low in world.COUNTRIES or low in world.REGIONS or b in world.CODES or low in place.FOREIGN_CITIES:
                return True
        c = world.city(part)
        if c and c.country and c.big and not c.states:
            return True
    return False


def _american_namesake(location: str) -> bool:
    """Whether the location is just a city abroad that shares its name with one in the U.S. ("Naples")."""
    c = world.city(location or "")
    return bool(c and c.states)


def _title_place(title: str) -> str | None:
    """The side of the border of the city that ends a title ("AI Trainer, Tamil (Freelance - Madurai)"), when there is
    no doubt about it."""
    last = re.split(r"\s[-–—]\s|[()|]", title.rstrip(" )"))[-1].strip()
    if last == title.strip() or place.NOT_A_PLACE.search(last):
        return None
    c = world.city(last)
    if c and c.country and c.country not in US and not c.states:
        return "abroad"
    return "us" if re.search(r",\s*(?:US|USA|[A-Z]{2})$", last) and _sides(last) == {"us"} else None


def where(location: str, country: str = "", title: str = "", text: str = "", board: Board = NO_BOARD) -> Where:
    """Whether the job is in the U.S. `country` is what the source's own country field says, if it has one."""
    mostly_us = board.us >= 5 and board.us >= 20 * board.abroad
    mostly_abroad = board.abroad >= 5 and board.abroad >= 20 * board.us
    codes = _codes(country, location)
    if US & codes:
        return Where("us", "source")
    sides = _sides(location)
    if "us" in sides and (not codes or _surely_us(location, codes)):  # one of its places is enough
        if codes or board.abroad <= max(board.us, 4) or not all(map(place.doubtful, place._parts(location))):
            return Where("us", "location", bool(codes) or not place.code_first(location))
        sides = frozenset()  # "Warwick", from a company whose other jobs are in England
    if codes:
        return Where("abroad", "source")
    if sides and not (mostly_us and _american_namesake(location)):
        return Where("abroad", "location", _spelled_out(location))
    if _foreign_script(location) or _foreign_script(title):
        return Where("abroad", "script")
    remote = only_remote(location)
    market = re.sub(r"\b(?:Latin|South|Central) America\b", "", title or "")  # whom it serves, or a kind of Spanish
    for rule, words in (("location area", location), ("title", market)):
        named = _named(words)
        if named:  # "Officer (Scotland CI)" in "16 Locations" is in North Carolina: a page that can tell is asked
            sure = rule != "title" or "us" in named or remote
            return Where("us" if "us" in named else "abroad", rule, sure)
    if remote and (side := _title_place(title)):
        return Where(side, "title city")
    lines = [m.group(1) for m in PLACE_LINE.finditer(text or "")][:5]
    named = {s for line in lines for s in (_sides(line) | _named(line))}
    if named:
        return Where("us" if "us" in named else "abroad", "text line")
    signs = [m.group() for m in US_SIGNS.finditer(text or "")]
    if not remote and board.abroad and 4 * board.abroad >= board.us and all(map(BOILERPLATE.fullmatch, signs)):
        signs = []
    us, abroad = len(signs), len(ABROAD_SIGNS.findall(text or ""))
    if us > abroad:
        return Where("us", "text", remote)
    if abroad > us or _foreign_language(text):
        return Where("abroad", "text", False)
    if remote:
        return Where("abroad", "employer", False) if mostly_abroad else Where("remote", "remote")
    if mostly_us or mostly_abroad:
        return Where("us" if mostly_us else "abroad", "employer", False)
    return Where("unknown", "", False)


def only_remote(location: str) -> bool:
    """Whether the location says the job is remote or open to anywhere, and names no place at all."""
    return bool(ONLY_REMOTE.search(location or "")) and not ANYWHERE.sub("", location or "").strip()
