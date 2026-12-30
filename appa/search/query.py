"""The search request (Query), its checks, and the page cursor.

Every value is checked here before any SQL is built. A bad value raises BadQuery with a short plain
sentence that is safe to show (it never contains internal details).
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass, field, fields
from datetime import date, datetime

from appa.search.reading import MAX_CHARS

LEVELS = ("new_grad", "entry", "intern", "mid", "senior", "unconfirmed", "mixed")
SPONSORSHIP = ("yes", "no", "unknown")
CITIZENSHIP = ("required", "not_mentioned")
CLEARANCE = ("required", "preferred", "not_mentioned")
WORKPLACE = ("remote", "hybrid", "onsite", "unknown")
JOB_TYPES = ("full_time", "part_time", "contract", "internship", "temporary", "unknown")
FAMILIES = (
    "software", "data_ml", "it_security", "hardware", "engineering", "product", "design", "science_research",
    "sales", "marketing", "customer_support", "operations", "finance_accounting", "legal", "people_hr",
    "healthcare", "education", "consulting", "admin", "trades_manufacturing", "retail_hospitality",
    "media_writing", "other",
)  # fmt: skip
WINDOWS = {"1d": 1, "3d": 3, "7d": 7, "30d": 30, "90d": 90}
WINDOW_HELP = (
    "window must be 1d, 3d, 7d, 30d, 90d, week, month, all, a month like 2026-12, a day like 2026-12-27 "
    "or a range like 2026-12-01..2026-12-27"
)
MAX_RANGE_DAYS = 3660
MAX_LIMIT = 50
MAX_PAGE = 200  # numbered pages reach as far as the count does (engine.COUNT_CAP jobs); cursors have no end
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # ASCII digits only (\d also takes other scripts' digits)
_MONTH = re.compile(r"[0-9]{4}-[0-9]{2}")
_RANGE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})\.\.([0-9]{4}-[0-9]{2}-[0-9]{2})")
_CODE = re.compile(r"[A-Za-z]{2}")  # ASCII letters, checked before uppercasing ("ſ".upper() is "S")
# A place from the location filter: a country "US", a U.S. state "US-NY", or a city "US-NY/New York", "GB/London".
# City names are letters with spaces, dots, apostrophes and hyphens ("St. Louis", "Coeur d'Alene").
_PLACE = re.compile(r"[A-Z]{2}(?:-[A-Z]{2})?(?:/[^\W\d_](?:[^\W\d_]|[ .'’-]){0,39})?")
MAX_PLACES = 10
PLACE_HELP = 'place must be a country "US", a U.S. state "US-NY", or a city "US-NY/New York" or "GB/London"'
_WHOLE = re.compile(r"-?[0-9]{1,12}")
_MAX_ID = 2**63 - 1

# The list filters, the values each may take, and the jobs column it filters.
CHOICES = {
    "levels": (LEVELS, "level"),
    "sponsorship": (SPONSORSHIP, "sponsorship"),
    "citizenship": (CITIZENSHIP, "citizenship"),
    "clearance": (CLEARANCE, "clearance"),
    "workplace": (WORKPLACE, "workplace"),
    "job_type": (JOB_TYPES, "job_type"),
    "family": (FAMILIES, "family"),
}


class BadQuery(ValueError):
    """A search value we can't use; the message is safe to show."""


def _choices(name: str, value, allowed: tuple[str, ...]) -> tuple[str, ...]:
    """A filter's values as a tuple: accepts None, a comma list "a,b" or a list; each must be allowed."""
    if value is None or value == "":
        return ()
    items = value.split(",") if isinstance(value, str) else list(value)
    out = []
    for item in items:
        if not isinstance(item, str):
            raise BadQuery(f"{name} must be text")
        item = item.strip().lower()
        if not item:
            continue
        if item not in allowed:
            if len(allowed) > 8:
                raise BadQuery(f"{name} has a value we don't know")
            raise BadQuery(f"{name} must be one of: {', '.join(allowed)}")
        if item not in out:
            out.append(item)
    return tuple(out)


def _int(name: str, value, low: int, high: int) -> int | None:
    """An optional whole number between low and high."""
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise BadQuery(f"{name} must be a whole number")
    # int() alone would also take "1_000" and digits from other scripts ("٥").
    if isinstance(value, str) and not _WHOLE.fullmatch(value.strip()):
        raise BadQuery(f"{name} must be a whole number")
    n = int(value)
    if not low <= n <= high:
        raise BadQuery(f"{name} must be between {low} and {high}")
    return n


def _places(value) -> tuple[str, ...]:
    """The place filter as a tuple of checked places, without repeats (raises BadQuery)."""
    if not value:
        return ()
    items = value.split(",") if isinstance(value, str) else list(value)
    out: list[str] = []
    for item in items:
        p = " ".join(str(item).split())
        if not p:
            continue
        if not _PLACE.fullmatch(p):
            raise BadQuery(PLACE_HELP)
        if p not in out:
            out.append(p)
    if len(out) > MAX_PLACES:
        raise BadQuery(f"place takes at most {MAX_PLACES} places")
    return tuple(out)


@dataclass(frozen=True)
class Query:
    """One search: a title query plus filters. Construct it with raw values; they are checked and cleaned."""

    q: str = ""
    levels: tuple[str, ...] = ()
    # '1d' | '3d' | '7d' | '30d' | '90d' | 'week' (since Monday) | 'month' (since the 1st) | 'all' (same as
    # none) | 'YYYY-MM' (that month) | 'YYYY-MM-DD' (that day) | 'YYYY-MM-DD..YYYY-MM-DD' (those days, both
    # included); days, weeks and months are New York time
    window: str | None = None
    sponsorship: tuple[str, ...] = ()
    citizenship: tuple[str, ...] = ()
    clearance: tuple[str, ...] = ()
    workplace: tuple[str, ...] = ()
    country: str | None = None  # ISO 3166 alpha-2, e.g. "US"
    region: str | None = None  # US state code, e.g. "NY"
    place: tuple[str, ...] = ()  # jobs in any of these places ("US-NY/New York", "US-CA", "GB"); see _PLACE
    job_type: tuple[str, ...] = ()
    family: tuple[str, ...] = ()
    salary_min: int | None = None  # yearly; jobs whose posted range reaches it
    deadline_within: int | None = None  # days: jobs whose apply-by date is today or within this many days
    hide_reposts: bool = False
    cursor: str | None = None  # where the last page ended; or
    page: int = 1  # a page by its number, for people. New jobs shift numbered pages, so reading everything needs cursor
    limit: int = MAX_LIMIT
    use_level_words: bool = True  # False when the person removed the level chip the query's words made
    day: date | None = field(default=None, init=False)  # the window's day, when it is a date
    month: date | None = field(default=None, init=False)  # the window's month (its first day), when it is one
    until: date | None = field(default=None, init=False)  # a range's last day (`day` is its first)

    def __post_init__(self):
        """Check and clean every value (raises BadQuery)."""
        set_ = object.__setattr__
        q = self.q or ""
        if not isinstance(q, str):
            raise BadQuery("q must be text")
        if len(q) > MAX_CHARS:
            raise BadQuery(f"q must be at most {MAX_CHARS} characters")
        set_(self, "q", q)
        for name, (allowed, _col) in CHOICES.items():
            set_(self, name, _choices(name, getattr(self, name), allowed))
        w = self.window or None
        if w is not None:
            if not isinstance(w, str):
                raise BadQuery(WINDOW_HELP)
            w = w.strip().lower()
            r = _RANGE.fullmatch(w)
            if w == "all":
                w = None
            elif r:
                try:
                    a, b = date.fromisoformat(r.group(1)), date.fromisoformat(r.group(2))
                except ValueError:
                    raise BadQuery("window range has a date that is not real") from None
                if a.year < 2000 or b < a or (b - a).days > MAX_RANGE_DAYS:
                    raise BadQuery("window range must run forward, from 2000 on, over at most 10 years")
                set_(self, "day", a)
                set_(self, "until", b)
            elif w not in WINDOWS and w not in ("month", "week"):
                if _MONTH.fullmatch(w):
                    w += "-01"
                    name = "month"
                elif _DAY.fullmatch(w):
                    name = "day"
                else:
                    raise BadQuery(WINDOW_HELP)
                try:
                    d = date.fromisoformat(w)
                except ValueError:
                    word = "date" if name == "day" else "month"
                    raise BadQuery(f"window {word} is not a real {word}") from None
                if d.year < 2000:
                    raise BadQuery("window date is too early")
                set_(self, name, d)
                w = w[:7] if name == "month" else w
        set_(self, "window", w)
        for name in ("country", "region"):
            v = getattr(self, name) or None
            if v is not None:
                if not isinstance(v, str) or not _CODE.fullmatch(v.strip()):
                    raise BadQuery(f"{name} must be a two-letter code")
                v = v.strip().upper()
            set_(self, name, v)
        set_(self, "place", _places(self.place))
        set_(self, "salary_min", _int("salary_min", self.salary_min, 0, 10_000_000))
        set_(self, "deadline_within", _int("deadline_within", self.deadline_within, 0, 366))
        limit = _int("limit", self.limit, 1, MAX_LIMIT)
        set_(self, "limit", MAX_LIMIT if limit is None else limit)
        page = _int("page", self.page, 1, MAX_PAGE)
        set_(self, "page", 1 if page is None else page)
        if self.cursor and self.page > 1:
            raise BadQuery("use page or cursor, not both")
        set_(self, "hide_reposts", bool(self.hide_reposts))
        set_(self, "use_level_words", bool(self.use_level_words))
        if self.cursor:
            decode_cursor(self.cursor)  # checked now, so a bad cursor fails before any query
        else:
            set_(self, "cursor", None)

    def without(self, name: str) -> Query:
        """The same query with one list filter cleared (facets count a filter's values ignoring itself)."""
        values = {f.name: getattr(self, f.name) for f in fields(self) if f.init}
        values[name] = ()
        return Query(**values)


# ---- cursor -----------------------------------------------------------------------------------------
# A cursor is where the last page ended: base64 of "dropped_at|id" (dropped_at '' for undated jobs,
# which come after every dated one). It isn't signed: it only says where to resume, so a made-up one
# can do no more than any other valid position. It is fully checked before use.


def encode_cursor(dropped_at: datetime | None, job_id: int) -> str:
    """The opaque cursor for 'after this job'."""
    raw = f"{dropped_at.isoformat() if dropped_at else ''}|{job_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime | None, int]:
    """(dropped_at, id) from a cursor, or BadQuery if it isn't one we made."""
    bad = BadQuery("cursor is not valid")
    if not isinstance(cursor, str) or len(cursor) > 120 or not re.fullmatch(r"[A-Za-z0-9_-]+", cursor):
        raise bad
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise bad from None
    when, sep, ident = raw.partition("|")
    if not sep or not ident.isdigit() or not 0 < int(ident) <= _MAX_ID:
        raise bad
    dropped = None
    if when:
        try:
            dropped = datetime.fromisoformat(when)
        except ValueError:
            raise bad from None
        if dropped.tzinfo is None:
            raise bad
    return dropped, int(ident)
