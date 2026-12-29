"""Search-as-you-type and symbol words (C++, C#), against the test database."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from appa.core.normalize import search_text
from appa.search import Query, find, read, refresh_words
from appa.search.engine import completions

TITLES = {
    "coord": "HR Coordinator",
    "analyst": "Data Analyst",
    "cpp": "C++ Developer",
    "csharp": "C# Developer",
    "csuite": "C-Suite Executive Assistant",
    "career": "ML Engineer, Early Career",
    "cust": "Customer Success Manager",
}


@pytest.fixture
def typing(pg):
    """A small board, and a function that searches it as appa_web and returns the exact matches' names."""
    ids = {}
    now = datetime.now(UTC)
    with pg.connect("poller") as c:
        for i, (name, title) in enumerate(TITLES.items()):
            row = c.execute(
                "INSERT INTO jobs (key, company, company_norm, title, title_norm, url, public, dropped_at)"
                " VALUES (%s, 'X', 'x', %s, %s, %s, true, %s) RETURNING id",
                (f"t:{name}", title, search_text(title), f"https://x.example/{name}", now - timedelta(minutes=i)),
            ).fetchone()
            ids[row["id"]] = name
        refresh_words(c)
        c.commit()
    conn = pg.connect("web")

    def search(q: str):
        """(names of exact title matches, the page)."""
        page = find(conn, Query(q=q))
        return {ids[j["id"]] for j in page.jobs if not j["close_match"]}, page

    search.conn = conn
    yield search
    conn.close()


@pytest.mark.parametrize(
    "q,want",
    [
        ("coordina", {"coord"}),  # longer than the stem 'coordin'
        ("hr coordinat", {"coord"}),
        ("data analy", {"analyst"}),  # "analy" stems to 'anali', which 'analyst' doesn't start with
        ("data analyst", {"analyst"}),
    ],
)
def test_a_half_typed_word_finds_the_title(typing, q, want):
    got, page = typing(q)
    assert got == want
    assert not page.reading.corrections  # completions are not shown as typo fixes


def test_completions_are_common_title_words_with_that_start(typing):
    with typing.conn.transaction():
        assert completions(typing.conn, "coordina") == ["coordinator"]
        assert completions(typing.conn, "co") == []  # too short to be worth it
        assert completions(typing.conn, "c++") == []


@pytest.mark.parametrize(
    "q,want",
    [
        ("c++", {"cpp"}),  # was 'c':*, which also found Customer, Coordinator, Career...
        ("c++ ", {"cpp"}),
        ("c# ", {"csharp"}),  # full-text search sees both as "c"
        ("c#", {"csharp"}),
        ("c+", {"cpp"}),  # still typing
        ("c++ developer", {"cpp"}),
    ],
)
def test_symbol_words_must_be_in_the_title_as_written(typing, q, want):
    got, _ = typing(q)
    assert got == want


def test_symbol_words_are_never_a_prefix_in_the_tsquery():
    r = read("c++")
    assert r.tsquery == "'c++'" and r.symbols == ("c++",) and r.prefix == "c++"
    assert read("python dev").prefix == "dev" and read("python dev ").prefix == ""


def test_completions_join_the_last_word_only():
    r = read("hr coordina", completions=["coordinator"])
    assert r.tsquery.endswith("('coordina':* | 'coordinator')") and r.tsquery.count("coordinator") == 1
    assert read("hr coordina ", completions=["coordinator"]).completions == ()  # finished word: nothing to complete


def test_hostile_completion_never_reaches_the_tsquery():
    r = read("dev", completions=["x' | 'y", "ok"])
    assert "x'" not in r.tsquery and "'ok'" in r.tsquery


def test_web_can_read_the_word_list(typing):
    with typing.conn.transaction():
        assert typing.conn.execute("SELECT count(*) AS n FROM title_words").fetchone()["n"] > 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege), typing.conn.transaction():
        typing.conn.execute("DELETE FROM title_words")
