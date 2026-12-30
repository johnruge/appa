"""Title search and filters for the job board (see docs/board-spec.md).

    read(q) -> Reading                 how a title query is understood (pure, no database)
    find(conn, Query) -> Page          one page of public jobs, newest first, by cursor or by number
    facets(conn, Query) -> dict        counts per level, family, sponsorship, workplace, job type
    refresh_words(conn) -> int         rebuild the typo dictionary (the poller calls it after reads)

`conn` is the caller's psycopg connection with dict rows (appa_web for reads, appa_poller for refresh).
Bad input raises BadQuery, whose message is safe to show.
"""

from appa.search.aliases import VERSION as ALIASES_VERSION
from appa.search.engine import Page, facets, find, refresh_words
from appa.search.query import BadQuery, Query
from appa.search.reading import Reading, read

__all__ = ["ALIASES_VERSION", "BadQuery", "Page", "Query", "Reading", "facets", "find", "read", "refresh_words"]
