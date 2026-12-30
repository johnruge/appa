"""Search and filters in Postgres: find() for a page of jobs, facets() for counts, refresh_words() for
the typo dictionary.

Every value is a bound parameter; column names come only from this code, quoted with psycopg.sql.
Only public jobs are ever returned. Live views hide closed jobs; a past day keeps them (marked closed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from psycopg import sql

from appa.search import aliases as table
from appa.search import query as q_
from appa.search.query import Query, decode_cursor, encode_cursor
from appa.search.reading import Reading, mark_fuzzy, read

FEW = 20  # fewer exact title matches than this adds close (trigram) matches, labelled as such
FUZZY_THRESHOLD = 0.5  # pg_trgm word_similarity a close match needs
RARE = 20  # a word in fewer titles than this may be a typo...
RATIO = 50  # ...when a neighbour is in at least this many times more titles
COUNT_CAP = 10_000  # total_estimate counts at most this many
COMPLETIONS = 8  # at most this many title words are searched for a half-typed last word
TZ = "America/New_York"  # "a day" means a day here

_FIXABLE = re.compile(r"^[a-z]{3,40}$")
_COMPLETABLE = re.compile(r"^[a-z0-9]{3,40}$")
_REVERSE = table.reverse()

# What a job looks like in results: facts only, never the posting text.
COLUMNS = (
    "id", "company", "title", "location", "url", "ats", "level", "levels", "years_min", "years_max", "sponsorship",
    "citizenship", "clearance", "workplace", "country", "region", "places", "job_type", "family", "salary_min",
    "salary_max", "salary_currency", "deadline", "start_date", "start_immediately", "posted_at", "first_seen_at",
    "dropped_at", "closed_at", "repost_of",
)  # fmt: skip
FACETS = {
    "level": q_.LEVELS,  # counted from the levels array (a job open to several levels counts in each)
    "family": q_.FAMILIES,
    "sponsorship": q_.SPONSORSHIP,
    "workplace": q_.WORKPLACE,
    "job_type": q_.JOB_TYPES,
}
GROUPED = tuple(f for f in FACETS if f != "level")  # the facets counted by one GROUP BY column


@dataclass(frozen=True)
class Page:
    """One page of results, the cursor for the next (None at the end), and how the query was read."""

    jobs: list[dict]
    next_cursor: str | None
    reading: Reading
    total_estimate: int  # matching jobs, counted up to COUNT_CAP


class _Where:
    """SQL conditions joined by AND, with their bound values in the same order."""

    def __init__(self):
        """An empty condition list (true)."""
        self.parts: list[sql.Composable] = []
        self.params: list = []

    def add(self, text: str, *params, **names) -> _Where:
        """Add one condition; {name} slots take identifiers, %s slots take bound values."""
        self.parts.append(sql.SQL(text).format(**{k: sql.Identifier(v) for k, v in names.items()}))
        self.params.extend(params)
        return self

    def extend(self, other: _Where) -> _Where:
        """Add every condition of another list."""
        self.parts += other.parts
        self.params += other.params
        return self

    def as_sql(self) -> sql.Composable:
        """The conditions as one SQL expression."""
        return sql.SQL(" AND ").join(self.parts) if self.parts else sql.SQL("TRUE")


# ---- typo correction --------------------------------------------------------------------------------


def corrections(conn, words: tuple[str, ...]) -> dict[str, list[str]]:
    """Likely spellings for words that look like typos: missing from titles, or rare next to a far more
    common close word ("foward" -> forward, "enginer" -> engineer). At most two per word."""
    todo = [w for w in dict.fromkeys(words) if _FIXABLE.match(w) and w not in table.EQUIVALENT and w not in _REVERSE]
    if not todo:
        return {}
    rows = conn.execute(
        """
        SELECT q.w AS typed, c.word AS fix
        FROM unnest(%s::text[]) AS q(w)
        LEFT JOIN title_words own ON own.word = q.w
        CROSS JOIN LATERAL (
          SELECT t.word, t.ndoc, levenshtein(t.word, q.w) AS d
          FROM title_words t
          WHERE t.word %% q.w AND t.word <> q.w
            AND levenshtein(t.word, q.w) <= CASE WHEN length(q.w) <= 5 THEN 1 ELSE 2 END
            AND (own.ndoc IS NULL OR t.ndoc >= %s * own.ndoc)
          ORDER BY d, t.ndoc DESC, t.word
          LIMIT 2
        ) c
        WHERE COALESCE(own.ndoc, 0) < %s
        ORDER BY q.w, c.d, c.ndoc DESC, c.word
        """,
        (todo, RATIO, RARE),
    ).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r["typed"], []).append(r["fix"])
    return out


def completions(conn, prefix: str) -> list[str]:
    """The most common title words starting with a half-typed last word ("coordina" -> coordinator).
    Searching them too matters because the prefix is stemmed: "analy" becomes 'anali', which the stem
    of "analyst" doesn't start with, and "coordina" is longer than the stem 'coordin'."""
    if not _COMPLETABLE.match(prefix):
        return []
    # The prefix is only letters and digits, so it has no LIKE wildcards in it.
    rows = conn.execute(
        "SELECT word FROM title_words WHERE word LIKE %s AND word <> %s ORDER BY ndoc DESC, word LIMIT %s",
        (prefix + "%", prefix, COMPLETIONS),
    ).fetchall()
    return [r["word"] for r in rows]


def understand(conn, query: Query) -> Reading:
    """Read the query, with typo fixes and completions looked up in this database's title words."""
    first = read(query.q, use_level_words=query.use_level_words)
    more = completions(conn, first.prefix)
    # A half-typed word that real title words start with isn't a typo ("softwa" isn't "software" misspelt).
    fixes = corrections(conn, tuple(w for w in first.words if not (more and w == first.prefix)))
    return read(query.q, fixes, query.use_level_words, more) if fixes or more else first


# ---- conditions -------------------------------------------------------------------------------------


def _exact(reading: Reading) -> tuple[str, list]:
    """The SQL (and its values) for "the title has the query's words": the full-text match, and each
    word with + or # found as written, since full-text search keeps only "c" of "c++" and "c#"."""
    text = "title_tsv @@ to_tsquery('title_cfg', %s)"
    params: list = [reading.tsquery]
    for word in reading.symbols:
        text += " AND strpos(' ' || title_norm || ' ', %s) > 0"
        params.append(f" {word}" if word == reading.prefix else f" {word} ")
    return text, params


def _filters(query: Query, reading: Reading, fuzzy: bool) -> tuple[_Where, dict[str, _Where]]:
    """The query's filters as SQL: the shared ones, and each facet's own filter kept apart."""
    w = _Where().add("public")
    if query.day is not None:
        # That day (or range of days) in New York, closed jobs included: a record of what dropped then.
        w.add("dropped_at >= (%s::date)::timestamp AT TIME ZONE %s", query.day, TZ)
        w.add("dropped_at < (%s::date + 1)::timestamp AT TIME ZONE %s", query.until or query.day, TZ)
    elif query.month is not None:
        # That month in New York, closed jobs included, like a day.
        w.add("dropped_at >= (%s::date)::timestamp AT TIME ZONE %s", query.month, TZ)
        w.add("dropped_at < ((%s::date) + interval '1 month') AT TIME ZONE %s", query.month, TZ)
    else:
        w.add("closed_at IS NULL")
        if query.window in ("month", "week"):  # this month or week (from Monday) so far, in New York
            w.add("dropped_at >= date_trunc(%s, now() AT TIME ZONE %s) AT TIME ZONE %s", query.window, TZ, TZ)
        elif query.window:
            w.add("dropped_at >= now() - make_interval(days => %s)", q_.WINDOWS[query.window])
    own = {f: _Where() for f in FACETS}
    levels = tuple(dict.fromkeys(query.levels + reading.levels))
    if levels:
        own["level"].add("levels && %s::text[]", list(levels))  # every level the job is open to
    for name, (_allowed, column) in q_.CHOICES.items():
        values = getattr(query, name)
        if name != "levels" and values:
            (own[column] if column in own else w).add("{c} = ANY(%s)", list(values), c=column)
    # Where: a job counts in every place it lists ("SF; New York" is in both cities and both states).
    if query.region:
        w.add("places @> %s::text[]", [f"US-{query.region}"])
    if query.place:
        w.add("places && %s::text[]", list(query.place))
    if query.salary_min is not None:
        w.add("COALESCE(salary_max, salary_min) >= %s", query.salary_min)
    if query.deadline_within is not None:
        w.add("deadline >= (now() AT TIME ZONE %s)::date", TZ)
        w.add("deadline <= (now() AT TIME ZONE %s)::date + %s", TZ, query.deadline_within)
    if query.hide_reposts:
        w.add("repost_of IS NULL")
    if reading.tsquery:
        text, params = _exact(reading)
        if fuzzy:
            w.add(f"(({text}) OR %s <%% title_norm)", *params, reading.text)
        else:
            w.add(text, *params)
    return w, own


def _conditions(query: Query, reading: Reading, fuzzy: bool) -> _Where:
    """Every filter of the query as one SQL condition."""
    base, own = _filters(query, reading, fuzzy)
    for w in own.values():
        base.extend(w)
    return base


def _count(conn, where: _Where, cap: int) -> int:
    """How many jobs match, counting at most cap."""
    q = sql.SQL("SELECT count(*) AS n FROM (SELECT 1 FROM jobs WHERE {} LIMIT %s) x").format(where.as_sql())
    return conn.execute(q, [*where.params, cap]).fetchone()["n"]


def _plan(conn, query: Query) -> tuple[Reading, bool]:
    """Read the query and decide whether close matches are needed (fewer than FEW exact ones)."""
    reading = understand(conn, query)
    if not reading.tsquery or _count(conn, _conditions(query, reading, False), FEW) >= FEW:
        return reading, False
    conn.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)", (str(FUZZY_THRESHOLD),))
    return mark_fuzzy(reading), True


# ---- find -------------------------------------------------------------------------------------------


def _plain(value):
    """A value ready for JSON: dates and times as ISO text."""
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _job(row: dict) -> dict:
    """A result row as the API shows it."""
    job = {k: _plain(row[k]) for k in COLUMNS}
    job["reposted"] = row["repost_of"] is not None
    job["closed"] = row["closed_at"] is not None
    job["close_match"] = bool(row["close_match"])
    return job


def _select(conn, where: _Where, reading: Reading, fuzzy: bool, order: str, limit: int, skip: int = 0) -> list[dict]:
    """Rows matching where, in the given (constant) order and after the first `skip`, labelled when they are only
    close matches."""
    text, exact_params = _exact(reading) if fuzzy else ("", [])
    label = sql.SQL(f"NOT ({text})" if fuzzy else "false")
    q = sql.SQL(
        "SELECT {cols}, {label} AS close_match FROM jobs WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s"
    ).format(
        cols=sql.SQL(", ").join(sql.Identifier(c) for c in COLUMNS),
        label=label,
        where=where.as_sql(),
        order=sql.SQL(order),
    )
    params = exact_params + where.params + [limit, skip]
    return conn.execute(q, params).fetchall()


def find(conn, query: Query) -> Page:
    """One page of public jobs matching the query, newest dropped first (undated jobs last)."""
    with conn.transaction():
        reading, fuzzy = _plan(conn, query)
        after_when, after_id = decode_cursor(query.cursor) if query.cursor else (None, None)
        want = query.limit + 1  # one extra row says whether there is a next page
        skip = (query.page - 1) * query.limit  # 0 with a cursor
        rows: list[dict] = []
        if after_id is None or after_when is not None:
            w = _conditions(query, reading, fuzzy).add("dropped_at IS NOT NULL")
            if after_when is not None:
                w.add("(dropped_at, id) < (%s, %s)", after_when, after_id)
            rows = _select(conn, w, reading, fuzzy, "dropped_at DESC, id DESC", want, skip)
        # Jobs with no drop time (found by a source's first read) come after all dated ones, outside windows.
        if len(rows) < want and not query.window:
            if skip:  # this page starts after the dated jobs, or they fill its beginning
                dated = _conditions(query, reading, fuzzy).add("dropped_at IS NOT NULL")
                skip = 0 if rows else skip - _count(conn, dated, skip)
            w = _conditions(query, reading, fuzzy).add("dropped_at IS NULL")
            if after_when is None and after_id is not None:
                w.add("id < %s", after_id)
            rows += _select(conn, w, reading, fuzzy, "id DESC", want - len(rows), skip)
        total = _count(conn, _conditions(query, reading, fuzzy), COUNT_CAP)
    more = len(rows) > query.limit
    rows = rows[: query.limit]
    cursor = encode_cursor(rows[-1]["dropped_at"], rows[-1]["id"]) if more and rows else None
    return Page(jobs=[_job(r) for r in rows], next_cursor=cursor, reading=reading, total_estimate=total)


# ---- for résumé matching (appa/web/matching.py) ---------------------------------------------------------------------


def matching_ids(conn, query: Query, levels: list[str]) -> tuple[bytes | None, bytes | None, Reading]:
    """Every public job matching the query, as there are tens of thousands: their ids, ascending and packed 8 bytes each
    (int8send), and beside them each one's place in `levels`, from 1, or 0 for another level (int2send)."""
    with conn.transaction():
        reading, fuzzy = _plan(conn, query)
        where = _conditions(query, reading, fuzzy)
        q = sql.SQL("""
            SELECT string_agg(int8send(id), ''::bytea ORDER BY id) AS ids,
              string_agg(int2send(coalesce(array_position(%s::text[], level), 0)::int2), ''::bytea ORDER BY id)
                AS levels
            FROM jobs WHERE {}
        """)
        row = conn.execute(q.format(where.as_sql()), [levels, *where.params]).fetchone()
    return row["ids"], row["levels"], reading


def by_ids(conn, ids: list[int]) -> list[dict]:
    """These jobs as the list shows them, leaving out any that is no longer public."""
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in COLUMNS)
    q = sql.SQL("SELECT {cols}, false AS close_match FROM jobs WHERE id = ANY(%s) AND public").format(cols=cols)
    return [_job(r) for r in conn.execute(q, (ids,)).fetchall()]


# ---- facets -----------------------------------------------------------------------------------------


def facets(conn, query: Query) -> dict[str, dict[str, int]]:
    """Counts per level, family, sponsorship, workplace and job type under the query's filters, each
    ignoring its own filter (so you can see what picking another value would give). One table scan."""
    with conn.transaction():
        reading, fuzzy = _plan(conn, query)
        base, own = _filters(query, reading, fuzzy)
        # Each facet counts rows passing every other facet's filter.
        others = {f: _Where() for f in FACETS}
        for f in FACETS:
            for g, w in own.items():
                if g != f:
                    others[f].extend(w)
        counts = sql.SQL(", ").join(
            sql.SQL("count(*) FILTER (WHERE {}) AS {}").format(others[f].as_sql(), sql.Identifier(f"n_{f}"))
            for f in GROUPED
        )
        q = sql.SQL("SELECT {cols}, {counts} FROM jobs WHERE {base} GROUP BY GROUPING SETS ({sets})").format(
            cols=sql.SQL(", ").join(sql.Identifier(f) for f in GROUPED),
            counts=counts,
            base=base.as_sql(),
            sets=sql.SQL(", ").join(sql.SQL("({})").format(sql.Identifier(f)) for f in GROUPED),
        )
        params = [p for f in GROUPED for p in others[f].params] + base.params
        rows = conn.execute(q, params).fetchall()
        # A job counts under every level it is open to, so levels are counted from the levels array.
        lq = sql.SQL(
            "SELECT l AS level, count(*) AS n FROM jobs CROSS JOIN LATERAL unnest(levels) AS l "
            "WHERE {base} AND {own} GROUP BY l"
        ).format(base=base.as_sql(), own=others["level"].as_sql())
        level_rows = conn.execute(lq, base.params + others["level"].params).fetchall()
    out = {f: dict.fromkeys(values, 0) for f, values in FACETS.items()}
    for r in rows:
        for f in GROUPED:
            if r[f] is not None:  # the grouping set this row belongs to (these columns are never NULL)
                out[f][r[f]] = r[f"n_{f}"]
                break
    for r in level_rows:
        if r["level"] in out["level"]:
            out["level"][r["level"]] = r["n"]
    return out


# ---- the typo dictionary ----------------------------------------------------------------------------


def refresh_words(conn) -> int:
    """Rebuild title_words from the titles of public live jobs: each word and how many titles have it.
    Returns the number of words. Readers see the old list until this commits."""
    with conn.transaction():
        conn.execute("DELETE FROM title_words")
        cur = conn.execute(
            """
            INSERT INTO title_words (word, ndoc)
            SELECT x.w, count(*)
            FROM jobs j CROSS JOIN LATERAL (SELECT DISTINCT unnest(string_to_array(j.title_norm, ' ')) AS w) x
            WHERE j.public AND j.closed_at IS NULL AND x.w <> '' AND length(x.w) <= 64
            GROUP BY x.w
            """
        )
        return cur.rowcount
