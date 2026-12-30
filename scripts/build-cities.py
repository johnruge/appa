"""Build appa/tags/cities.tsv.gz: what a city's name alone says about where a job is.

    python scripts/build-cities.py path/to/cities5000.txt

The input is GeoNames' cities5000 (https://download.geonames.org/export/dump/cities5000.zip, CC BY 4.0: credit
GeoNames wherever the data is used). Each output line is: the name in lower case, what the name alone means, and
the U.S. states that have a city of that name. What it means is one of
    US-FL   one U.S. city, far bigger than any other of that name
    US      a U.S. city, but several states have one that size ("Springfield")
    GB      a city abroad (the biggest of that name; the country may be a guess, "abroad" isn't)
    ?       both the U.S. and another country have one that people would mean ("Cambridge", "Birmingham")
A trailing + marks a big city, whose name is looked for inside longer text ("Bloom Austin HQ"). A trailing ~ marks a
U.S. city that has a namesake abroad worth thinking of ("Warwick"), at least NAMESAKE of its size.
Only GeoNames' own name of each city is kept: its lists of other spellings hold thousands of odd ones. The few
English names that matter ("Cologne", "Bangalore") are in appa/tags/world.py.
"""

from __future__ import annotations

import gzip
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "appa" / "tags" / "cities.tsv.gz"
US_BIG, ABROAD_BIG = 150_000, 400_000  # people, for the + mark
US_LEAN, ABROAD_LEAN = 1.5, 8.0  # times bigger than its namesake across the border before the name alone decides
MIN_ABROAD = 15_000
NAMESAKE = 0.1  # Santa Monica also has namesakes of 5,000 people, which nobody means
# Names that are far more often an ordinary word in a location field than the city.
WORDS = set(
    "mobile normal enterprise commerce union central industry campus university mission reading nice bath split field "
    "independence liberal liberty national remote office home corporate hospital center centre main north south east "
    "west downtown midtown airport regional international virtual various flexible field based global base plant store "
    "warehouse branch clinic lab labs tower towers market street site floor of the and any all day time same date "
    "victoria georgia jordan male imperial energy opportunity".split()
)
_NAME = re.compile(r"[^\W\d_][^\W\d_ .'’-]*(?:[ .'’-]+[^\W\d_]+)*\.?")


def plain(name: str) -> str:
    """A name in lower case with its accents off."""
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().strip()


def main(path: str) -> None:
    """Read GeoNames' rows and write the names worth keeping."""
    found: dict[str, dict[str, int]] = defaultdict(dict)  # name -> {"US-FL" or "GB": people in the biggest}
    for line in open(path, encoding="utf-8"):
        c = line.rstrip("\n").split("\t")
        name, ascii_name, country, admin1, people = c[1], c[2], c[8], c[10], int(c[14] or 0)
        if c[7] == "PPLX":  # a section of a bigger city
            continue
        country, admin1 = ("US", "PR") if country == "PR" else (country, admin1)
        place = f"US-{admin1}" if country == "US" else country
        names = {name.lower(), plain(ascii_name), plain(name)}
        for n in names:
            if len(n) >= 3 and _NAME.fullmatch(n) and people > found[n].get(place, -1):
                found[n][place] = people
    lines = []
    for name, by_place in sorted(found.items()):
        us = sorted(((p, k) for k, p in by_place.items() if k.startswith("US")), reverse=True)
        abroad = sorted(((p, k) for k, p in by_place.items() if not k.startswith("US")), reverse=True)
        states = ",".join(sorted(k[3:] for _, k in us))
        most_us, most_abroad = (us[0][0] if us else 0), (abroad[0][0] if abroad else 0)
        if name in WORDS:
            means = "?"
        elif us and most_us >= US_LEAN * most_abroad:
            means = us[0][1] if len(us) == 1 or most_us >= 3 * us[1][0] else "US"
            means += "+" if most_us >= US_BIG else ""
        elif abroad and most_abroad >= ABROAD_LEAN * most_us:
            if most_abroad < MIN_ABROAD:
                continue
            means = abroad[0][1] + ("+" if most_abroad >= ABROAD_BIG else "")
        else:
            means = "?"
        means += "~" if us and most_abroad and most_abroad >= NAMESAKE * most_us else ""
        lines.append(f"{name}\t{means}\t{states}\n")
    with gzip.GzipFile(OUT, "wb", mtime=0) as f:
        f.write("".join(lines).encode())
    print(f"{len(lines)} names, {OUT.stat().st_size // 1000} KB -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
