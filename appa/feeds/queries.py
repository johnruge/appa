"""Search words for keyword-search sources (USAJOBS, Adzuna, Jooble...), so a run finds early-career jobs of
every kind, not only software.

FeedOptions.queries defaults to software titles. A search source calls `queries_for(opts)`: when the caller
left the defaults alone it gets BROAD instead; when the caller chose its own queries, those are kept.
"""

from __future__ import annotations

from appa.feeds import FeedOptions

# Early-career words that cut across job families (nursing, finance, trades, government, sales...).
BROAD = (
    "entry level",
    "new grad",
    "recent graduate",
    "graduate program",
    "junior",
    "trainee",
    "associate",
    "apprentice",
    "internship",
)


def queries_for(opts: FeedOptions) -> tuple[str, ...]:
    """The searches to run: BROAD when opts.queries is still the default, else the caller's own queries."""
    return BROAD if opts.queries == FeedOptions().queries else tuple(opts.queries)
