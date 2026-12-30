"""Names of countries and cities, for reading a location field.

`COUNTRIES` maps a country's names to its ISO code. `city(name)` says what a city's name alone means, from
cities.tsv.gz (built by scripts/build-cities.py from GeoNames, CC BY 4.0).
"""

from __future__ import annotations

import gzip
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

COUNTRIES = {
    "us": "US", "usa": "US", "u.s.": "US", "u.s.a.": "US", "u.s": "US", "u.s.a": "US", "united states": "US",
    "united states of america": "US", "the united states": "US", "estados unidos": "US",
    "uk": "GB", "u.k.": "GB", "gb": "GB", "united kingdom": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
    "great britain": "GB", "northern ireland": "GB", "canada": "CA", "germany": "DE", "deutschland": "DE",
    "france": "FR", "spain": "ES", "españa": "ES", "portugal": "PT", "italy": "IT", "italia": "IT",
    "netherlands": "NL", "the netherlands": "NL", "holland": "NL", "nederland": "NL", "ireland": "IE", "india": "IN",
    "australia": "AU", "japan": "JP", "mexico": "MX", "méxico": "MX", "brazil": "BR", "brasil": "BR",
    "colombia": "CO", "argentina": "AR", "chile": "CL", "poland": "PL", "polska": "PL", "romania": "RO",
    "greece": "GR", "armenia": "AM", "azerbaijan": "AZ", "kazakhstan": "KZ", "switzerland": "CH", "schweiz": "CH",
    "suisse": "CH", "sweden": "SE", "norway": "NO", "denmark": "DK", "finland": "FI", "austria": "AT",
    "österreich": "AT", "belgium": "BE", "belgique": "BE", "czechia": "CZ", "czech republic": "CZ", "israel": "IL",
    "singapore": "SG", "china": "CN", "hong kong": "HK", "hong kong sar": "HK", "macau": "MO", "macao": "MO",
    "taiwan": "TW", "south korea": "KR", "korea": "KR", "republic of korea": "KR", "philippines": "PH",
    "the philippines": "PH", "vietnam": "VN", "viet nam": "VN", "indonesia": "ID", "malaysia": "MY", "thailand": "TH",
    "new zealand": "NZ", "south africa": "ZA", "nigeria": "NG", "egypt": "EG", "uae": "AE", "u.a.e.": "AE",
    "united arab emirates": "AE", "saudi arabia": "SA", "ksa": "SA", "kingdom of saudi arabia": "SA", "qatar": "QA",
    "kuwait": "KW", "bahrain": "BH", "oman": "OM", "lebanon": "LB", "iraq": "IQ", "iran": "IR", "syria": "SY",
    "yemen": "YE", "turkey": "TR", "türkiye": "TR", "turkiye": "TR", "ukraine": "UA", "russia": "RU",
    "russian federation": "RU", "belarus": "BY", "moldova": "MD", "serbia": "RS", "croatia": "HR", "bulgaria": "BG",
    "hungary": "HU", "slovakia": "SK", "slovenia": "SI", "bosnia and herzegovina": "BA", "bosnia": "BA",
    "north macedonia": "MK", "macedonia": "MK", "montenegro": "ME", "kosovo": "XK", "albania": "AL", "estonia": "EE",
    "lithuania": "LT", "latvia": "LV", "iceland": "IS", "luxembourg": "LU", "malta": "MT", "cyprus": "CY",
    "monaco": "MC", "liechtenstein": "LI", "andorra": "AD", "gibraltar": "GI", "isle of man": "IM",
    "pakistan": "PK", "bangladesh": "BD", "sri lanka": "LK", "nepal": "NP", "bhutan": "BT", "maldives": "MV",
    "myanmar": "MM", "burma": "MM", "cambodia": "KH", "laos": "LA", "mongolia": "MN", "brunei": "BN",
    "timor-leste": "TL", "papua new guinea": "PG", "fiji": "FJ", "uzbekistan": "UZ", "kyrgyzstan": "KG",
    "tajikistan": "TJ", "turkmenistan": "TM", "afghanistan": "AF", "costa rica": "CR", "panama": "PA",
    "panamá": "PA", "guatemala": "GT", "honduras": "HN", "el salvador": "SV", "nicaragua": "NI", "belize": "BZ",
    "dominican republic": "DO", "república dominicana": "DO", "haiti": "HT", "jamaica": "JM", "cuba": "CU",
    "bahamas": "BS", "the bahamas": "BS", "barbados": "BB", "trinidad and tobago": "TT", "bermuda": "BM",
    "cayman islands": "KY", "aruba": "AW", "curaçao": "CW", "curacao": "CW", "saint lucia": "LC", "peru": "PE",
    "perú": "PE", "uruguay": "UY", "paraguay": "PY", "bolivia": "BO", "ecuador": "EC", "venezuela": "VE",
    "guyana": "GY", "suriname": "SR", "kenya": "KE", "ghana": "GH", "ethiopia": "ET", "tanzania": "TZ",
    "uganda": "UG", "rwanda": "RW", "zambia": "ZM", "zimbabwe": "ZW", "botswana": "BW", "namibia": "NA",
    "mozambique": "MZ", "angola": "AO", "cameroon": "CM", "senegal": "SN", "ivory coast": "CI",
    "côte d'ivoire": "CI", "cote d'ivoire": "CI", "mali": "ML", "burkina faso": "BF", "benin": "BJ", "togo": "TG",
    "sierra leone": "SL", "liberia": "LR", "gambia": "GM", "guinea": "GN", "gabon": "GA", "malawi": "MW",
    "madagascar": "MG", "mauritius": "MU", "seychelles": "SC", "somalia": "SO", "sudan": "SD", "south sudan": "SS",
    "libya": "LY", "tunisia": "TN", "algeria": "DZ", "morocco": "MA", "lesotho": "LS", "eswatini": "SZ",
    "democratic republic of the congo": "CD", "congo": "CG", "democratic republic of congo": "CD", "drc": "CD",
    "cape verde": "CV", "cabo verde": "CV", "burundi": "BI", "central african republic": "CF", "comoros": "KM",
    "djibouti": "DJ", "equatorial guinea": "GQ", "eritrea": "ER", "guinea-bissau": "GW", "mauritania": "MR",
    "niger": "NE", "réunion": "RE", "antigua and barbuda": "AG", "anguilla": "AI", "dominica": "DM",
    "french guiana": "GF", "grenada": "GD", "guadeloupe": "GP", "martinique": "MQ", "saint kitts and nevis": "KN",
    "saint martin (french part)": "MF", "sint maarten": "SX", "saint vincent and the grenadines": "VC",
    "turks and caicos islands": "TC", "turks and caicos": "TC", "british virgin islands": "VG", "greenland": "GL",
    "faroe islands": "FO", "guernsey": "GG", "san marino": "SM", "vatican city": "VA", "north korea": "KP",
    "state of palestine": "PS", "palestinian territories": "PS", "west bank": "PS", "solomon islands": "SB",
    "vanuatu": "VU", "tonga": "TO", "french polynesia": "PF", "new caledonia": "NC",
    # U.S. territories: they count as the U.S. (see scope.py)
    "guam": "GU", "u.s. virgin islands": "VI", "us virgin islands": "VI", "united states virgin islands": "VI",
    "american samoa": "AS", "northern mariana islands": "MP",
}  # fmt: skip

# Every ISO country code. (NV and WA are only U.S. states.)
ISO = frozenset(
    "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BW BY BZ CA CC "
    "CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB "
    "GD GE GF GG GH GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU ID IE IL IM IN IQ IR IS IT JE JM JO JP KE KG KH KI "
    "KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW "
    "MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PR PS PT PW PY QA RE RO RS RU RW SA SB SC "
    "SD SE SG SH SI SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG US UY UZ VA "
    "VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW".split()
)

# Parts of a country, by name. (A name that is also a U.S. city, like Ontario, is left to the bits beside it.)
REGIONS = {
    "ontario": "CA", "quebec": "CA", "québec": "CA", "british columbia": "CA", "alberta": "CA", "manitoba": "CA",
    "saskatchewan": "CA", "nova scotia": "CA", "new brunswick": "CA", "newfoundland and labrador": "CA",
    "prince edward island": "CA", "karnataka": "IN", "maharashtra": "IN", "telangana": "IN", "tamil nadu": "IN",
    "haryana": "IN", "uttar pradesh": "IN", "gujarat": "IN", "west bengal": "IN", "kerala": "IN", "rajasthan": "IN",
    "andhra pradesh": "IN", "punjab": "IN", "madhya pradesh": "IN", "new south wales": "AU", "nsw": "AU",
    "queensland": "AU", "qld": "AU", "western australia": "AU", "south australia": "AU", "tasmania": "AU",
    "bavaria": "DE", "bayern": "DE", "hessen": "DE", "nordrhein-westfalen": "DE", "north rhine-westphalia": "DE",
    "baden-württemberg": "DE", "baden-wurttemberg": "DE", "niedersachsen": "DE", "sachsen": "DE",
    "île-de-france": "FR", "ile-de-france": "FR", "lombardy": "IT", "lombardia": "IT", "catalonia": "ES",
    "cataluña": "ES", "comunidad de madrid": "ES", "greater london": "GB", "west midlands": "GB",
    "greater manchester": "GB", "west yorkshire": "GB", "south yorkshire": "GB", "berkshire": "GB",
    "lincolnshire": "GB", "worcestershire": "GB", "hertfordshire": "GB", "oxfordshire": "GB", "cambridgeshire": "GB",
    "hampshire": "GB", "lancashire": "GB", "cheshire": "GB", "surrey": "GB", "warwickshire": "GB",
    "nottinghamshire": "GB", "leicestershire": "GB", "northamptonshire": "GB", "buckinghamshire": "GB",
    "bedfordshire": "GB", "gloucestershire": "GB", "staffordshire": "GB", "derbyshire": "GB", "shropshire": "GB",
    "north yorkshire": "GB", "east sussex": "GB", "west sussex": "GB", "metro manila": "PH", "selangor": "MY",
    "jalisco": "MX", "nuevo león": "MX", "nuevo leon": "MX", "tamaulipas": "MX", "são paulo": "BR",
    "minas gerais": "BR", "zhejiang": "CN", "jiangsu": "CN", "guangdong": "CN",
}  # fmt: skip

# Two- and three-letter codes that can't be a U.S. state's: read as a country when they stand alone in a list.
CODES = {
    "NL": "NL", "FR": "FR", "ES": "ES", "PL": "PL", "JP": "JP", "SG": "SG", "AU": "AU", "CH": "CH", "SE": "SE",
    "IE": "IE", "BR": "BR", "MX": "MX", "CN": "CN", "HK": "HK", "KR": "KR", "TW": "TW", "PH": "PH", "VN": "VN",
    "MY": "MY", "TH": "TH", "AE": "AE", "NZ": "NZ", "ZA": "ZA", "TR": "TR", "RO": "RO", "HU": "HU", "CZ": "CZ",
    "DK": "DK", "FI": "FI", "BE": "BE", "GR": "GR", "PT": "PT", "UA": "UA", "BG": "BG", "RS": "RS", "HR": "HR",
    "EG": "EG", "NG": "NG", "KE": "KE", "PK": "PK", "LU": "LU", "CR": "CR", "PE": "PE", "CL": "CL",
    "ON": "CA", "QC": "CA", "BC": "CA", "AB": "CA", "MB": "CA", "SK": "CA", "NS": "CA", "NB": "CA", "GB": "GB",
    "ENG": "GB", "SCT": "GB", "GBR": "GB", "IND": "IN", "CHN": "CN", "JPN": "JP", "DEU": "DE", "FRA": "FR",
    "ESP": "ES", "ITA": "IT",
    "NLD": "NL", "POL": "PL", "MEX": "MX", "BRA": "BR", "AUS": "AU", "NZL": "NZ", "SGP": "SG", "HKG": "HK",
    "KOR": "KR", "TWN": "TW", "PHL": "PH", "VNM": "VN", "MYS": "MY", "THA": "TH", "IDN": "ID", "ZAF": "ZA",
    "ISR": "IL", "IRL": "IE", "CHE": "CH", "SWE": "SE", "NOR": "NO", "DNK": "DK", "FIN": "FI", "BEL": "BE",
    "AUT": "AT", "CZE": "CZ", "HUN": "HU", "ROU": "RO", "TUR": "TR", "UKR": "UA", "SAU": "SA", "QAT": "QA",
    "CRI": "CR", "COL": "CO", "ARG": "AR", "PER": "PE", "PRT": "PT", "GRC": "GR", "EGY": "EG", "NGA": "NG",
}  # fmt: skip

# English or older names of cities abroad that GeoNames lists under another name.
OTHER_NAMES = {
    "cologne": "DE", "munchen": "DE", "muenchen": "DE", "nuremberg": "DE", "dusseldorf": "DE", "bangalore": "IN",
    "gurgaon": "IN", "bombay": "IN",
    "calcutta": "IN", "madras": "IN", "trivandrum": "IN", "new delhi": "IN", "greater noida": "IN", "kiev": "UA",
    "cracow": "PL", "seville": "ES", "lucerne": "CH", "ghent": "BE", "antwerp": "BE", "gothenburg": "SE",
    "ho chi minh city": "VN", "saigon": "VN", "hanoi": "VN", "cdmx": "MX", "ciudad de méxico": "MX",
    "ciudad de mexico": "MX", "taguig": "PH", "taguig city": "PH", "city of taguig": "PH", "makati": "PH",
    "makati city": "PH", "city of makati": "PH", "quezon city": "PH", "tel aviv": "IL", "herzliya": "IL",
    "guatemala city": "GT", "hsinchu": "TW", "chiyoda": "JP", "chiyoda-ku": "JP", "minato-ku": "JP", "hinjewadi": "IN",
    "navi mumbai": "IN", "neuilly-sur-seine": "FR", "la défense": "FR", "canary wharf": "GB", "city of london": "GB",
    "king abdullah economic city": "SA", "mecca": "SA", "marigot": "MF",
}  # fmt: skip

_LONG = {"st": "saint", "ft": "fort", "mt": "mount"}
_SHORT = re.compile(r"\b(st|ft|mt)\b\.?(?= )")

DATA = Path(__file__).with_name("cities.tsv.gz")


class City(NamedTuple):
    """What a city's name alone means."""

    country: str | None  # None when people could mean a U.S. city or one abroad ("Cambridge")
    state: str | None  # the U.S. state, when one city of that name is far bigger than the others
    big: bool  # big enough to look for inside longer text
    states: frozenset[str]  # every U.S. state with a city of that name
    namesake: bool = False  # a U.S. city with a namesake abroad that people may mean ("Warwick")


@lru_cache(maxsize=1)
def _cities() -> dict[str, str]:
    """Each known name in lower case, with its "meaning<tab>states" (read once per process)."""
    with gzip.open(DATA, "rt", encoding="utf-8") as f:
        return dict(line.rstrip("\n").split("\t", 1) for line in f)


def city(name: str) -> City | None:
    """What the city's name alone means, or None when it isn't a known city."""
    n = name.lower().strip(" .")
    if n in OTHER_NAMES:
        return City(OTHER_NAMES[n], None, True, frozenset())
    got = _cities().get(n)
    if got is None and _SHORT.search(n):  # "St Louis", "Port St. Lucie"
        got = _cities().get(_SHORT.sub(r"\1.", n)) or _cities().get(_SHORT.sub(lambda m: _LONG[m.group(1)], n))
    if got is None:
        return None
    means, _, states = got.partition("\t")
    namesake, means = means.endswith("~"), means.rstrip("~")
    big, means = means.endswith("+"), means.rstrip("+")
    in_states = frozenset(filter(None, states.split(",")))
    if means == "?":
        return City(None, None, False, in_states, namesake)
    country, _, state = means.partition("-")
    return City(country, state or None, big, in_states, namesake)


def towns() -> list[str]:
    """The names, in lower case, that alone mean a big city in the U.S."""
    return [n for n, v in _cities().items() if v.startswith("US") and "+" in v.split("\t", 1)[0]]


@lru_cache(maxsize=1)
def big_cities() -> re.Pattern:
    """Matches the name of any big city whose name alone is clear, as whole words with their capitals."""
    names = [n for n, v in _cities().items() if "+" in v.split("\t", 1)[0] and len(n) >= 4] + [*OTHER_NAMES]
    return re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b", re.I)
