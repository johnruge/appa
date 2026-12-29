"""Query checks and the page cursor."""

from datetime import UTC, date, datetime

import pytest

from appa.search import BadQuery, Query
from appa.search.query import decode_cursor, encode_cursor


def test_defaults():
    q = Query()
    assert q.q == "" and q.levels == () and q.limit == 50 and q.window is None and q.cursor is None


def test_lists_accept_comma_text_or_lists():
    q = Query(levels="entry,new_grad", workplace=["remote", "hybrid"], sponsorship="yes")
    assert q.levels == ("entry", "new_grad") and q.workplace == ("remote", "hybrid") and q.sponsorship == ("yes",)


@pytest.mark.parametrize(
    "kw",
    [
        {"levels": "boss"},
        {"workplace": "moon"},
        {"family": "software; drop table jobs"},
        {"window": "2d"},
        {"window": "2026-02-30"},
        {"window": "1999-01-01"},
        {"country": "USA"},
        {"region": "N1"},
        {"salary_min": "lots"},
        {"salary_min": -1},
        {"deadline_within": 9999},
        {"limit": 51},
        {"limit": 0},
        {"limit": True},
        {"q": "x" * 201},
        {"q": 5},
        {"cursor": "not a cursor!"},
        {"cursor": "Zm9v"},  # "foo"
        {"limit": "1_0"},  # int() would take these three
        {"deadline_within": "\u0665"},  # Arabic-Indic five
        {"salary_min": "1e5"},
        {"window": "\uff12026-12-27"},  # a full-width digit
        {"country": "\u017f\u017f"},  # long s, which uppercases to S
        {"region": "n\u0130"},
    ],
)
def test_bad_values_are_refused_with_a_plain_message(kw):
    with pytest.raises(BadQuery) as e:
        Query(**kw)
    assert "Traceback" not in str(e.value) and len(str(e.value)) < 300


def test_window_day():
    q = Query(window="2026-12-20")
    assert q.window == "2026-12-20" and q.day == date(2026, 12, 20)
    assert Query(window="3D").window == "3d" and Query(window="3d").day is None


def test_window_month_and_all():
    q = Query(window="2026-11")
    assert q.window == "2026-11" and q.month == date(2026, 11, 1) and q.day is None
    assert Query(window="month").window == "month" and Query(window="90d").window == "90d"
    assert Query(window="all").window is None
    for bad in ("2026-13", "1999-05", "2026-1"):
        with pytest.raises(BadQuery):
            Query(window=bad)


def test_codes_are_uppercased():
    q = Query(country="us", region="ny")
    assert (q.country, q.region) == ("US", "NY")


def test_cursor_round_trip():
    when = datetime(2026, 12, 27, 15, 4, 5, 123456, tzinfo=UTC)
    assert decode_cursor(encode_cursor(when, 42)) == (when, 42)
    assert decode_cursor(encode_cursor(None, 7)) == (None, 7)


@pytest.mark.parametrize("raw", ["2026-12-27T00:00:00|0", "2026-12-27T00:00:00+00:00|-1", "x|1", "|", "1", "|1e3"])
def test_cursor_checks_its_values(raw):
    import base64

    c = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    with pytest.raises(BadQuery):
        decode_cursor(c)


def test_without_clears_one_filter():
    q = Query(q="nurse", workplace="remote", family="healthcare")
    assert q.without("workplace").workplace == () and q.without("workplace").family == ("healthcare",)


def test_window_week_and_range():
    assert Query(window="week").window == "week"
    q = Query(window="2026-12-01..2026-12-27")
    assert (q.day, q.until) == (date(2026, 12, 1), date(2026, 12, 27))
    assert Query(window="2026-12-05..2026-12-05").until == date(2026, 12, 5)
    for bad in ("2026-12-27..2026-12-01", "2026-12-01..2026-13-01", "1999-01-01..2000-01-02", "2000-01-01..2026-01-01"):
        with pytest.raises(BadQuery):
            Query(window=bad)
