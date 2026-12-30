"""find(), facets() and refresh_words() against the test database: jobs inserted as appa_poller,
searched as appa_web."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest

from appa.core.normalize import company as norm_company
from appa.core.normalize import search_text
from appa.search import BadQuery, Query, engine, facets, find, refresh_words

NY = ZoneInfo("America/New_York")
NOW = datetime.now(UTC)
DAY = (NOW.astimezone(NY) - timedelta(days=10)).date()  # a past day, in New York


def ago(hours: float) -> datetime:
    """A time this many hours before now."""
    return NOW - timedelta(hours=hours)


def on_day(hour: int, minute: int = 0, days: int = 0) -> datetime:
    """A New York time on DAY (or days after it)."""
    return datetime(DAY.year, DAY.month, DAY.day, hour, minute, tzinfo=NY) + timedelta(days=days)


# name: (title, fields). Defaults: public, live, dropped 2 hours ago.
SEED = {
    "fde1": ("Forward Deployed Engineer", {"level": "new_grad", "family": "software", "workplace": "onsite"}),
    "fde2": ("Forward Deployed Software Engineer, New Grad", {"level": "new_grad", "family": "software"}),
    "fde3": ("FDE - Federal", {"level": "mid", "family": "software", "dropped_at": ago(30)}),
    "fde_closed": ("Forward Deployed Engineer", {"closed_at": ago(1), "dropped_at": ago(5)}),
    "fde_private": ("Forward Deployed Engineer", {"public": False}),
    "sol1": ("Solutions Engineer", {"family": "sales", "level": "entry"}),
    "swe1": (
        "Software Engineer I",
        {"level": "entry", "sponsorship": "yes", "workplace": "remote", "country": "US", "places": ["US"]},
    ),
    "swe2": ("Software Engineer, New Grad 2027", {"level": "new_grad", "sponsorship": "no", "workplace": "hybrid"}),
    "swe3": ("Senior Software Engineer", {"level": "senior", "sponsorship": "yes", "dropped_at": ago(60)}),
    "swe4": ("SWE Intern", {"level": "intern", "job_type": "internship", "dropped_at": ago(100)}),
    "swe5": ("Software Development Engineer", {"level": "entry", "dropped_at": ago(150)}),
    "swe6": ("Staff Software Engineer", {"level": "senior", "dropped_at": ago(24 * 20)}),
    "swe_backfill": ("Software Engineer", {"level": "entry", "dropped_at": None}),
    "swe_repost": ("Software Engineer I", {"level": "entry", "repost_of": "swe1"}),
    "ml1": ("Machine Learning Engineer", {"level": "entry", "family": "data_ml", "salary_min": 150000}),
    "ml2": ("ML Engineer, Early Career", {"level": "new_grad", "family": "data_ml", "salary_max": 120000}),
    "ai1": ("AI Research Scientist", {"level": "mid", "family": "science_research"}),
    "rn1": (
        "Registered Nurse - ICU",
        {
            "level": "unconfirmed",
            "family": "healthcare",
            "country": "US",
            "region": "NY",
            "places": ["US", "US-NY", "US-NY/New York"],
        },
    ),
    "rn2": (
        "RN, Med Surg (New Grad)",
        {
            "level": "new_grad",
            "family": "healthcare",
            "country": "US",
            "region": "CA",
            "places": ["US", "US-CA", "US-CA/San Francisco", "US-NY", "US-NY/New York"],
        },
    ),
    "acct1": ("Staff Accountant", {"level": "entry", "family": "finance_accounting", "deadline": 5}),
    "acct2": ("Accounting Analyst", {"level": "entry", "family": "finance_accounting", "deadline": 40}),
    "audit": ("Internal Auditor", {"level": "entry", "family": "finance_accounting"}),
    "intern1": ("Finance Intern", {"level": "intern", "family": "finance_accounting", "job_type": "internship"}),
    "pm1": ("Product Manager", {"level": "mid", "family": "product"}),
    "pm2": ("Project Manager", {"level": "mid", "family": "operations"}),
    "pm3": ("Associate Product Manager", {"level": "new_grad", "family": "product"}),
    "da1": ("Data Analyst", {"level": "entry", "family": "data_ml", "citizenship": "required"}),
    "da2": ("Junior Data Analyst", {"level": "entry", "family": "data_ml", "clearance": "required"}),
    "fs1": ("Full Stack Developer", {"level": "entry", "family": "software"}),
    "fs2": ("Fullstack Engineer", {"level": "entry", "family": "software"}),
    "cpp": ("C++ Developer", {"level": "mid", "family": "software"}),
    "ops1": ("Operations Associate", {"level": "entry", "family": "operations", "job_type": "full_time"}),
    "sre1": ("Site Reliability Engineer", {"level": "mid", "family": "software"}),
    "qa1": ("QA Engineer", {"level": "entry", "family": "software"}),
    "sales1": ("Sales Development Representative", {"level": "entry", "family": "sales"}),
    "hr1": ("HR Coordinator", {"level": "entry", "family": "people_hr"}),
    "teach": ("Math Teacher", {"level": "unconfirmed", "family": "education", "job_type": "part_time"}),
    "barista": ("Barista", {"level": "unconfirmed", "family": "retail_hospitality", "job_type": "part_time"}),
    "mech": ("Mechanical Engineer", {"level": "entry", "family": "engineering"}),
    "elec": ("Electrical Engineer II", {"level": "mid", "family": "hardware"}),
    "design": ("Product Designer", {"level": "mid", "family": "design", "workplace": "remote"}),
    # On DAY (a past day in New York): two live, one closed since, one private, two just outside the day.
    "day1": ("Data Engineer", {"dropped_at": on_day(9), "family": "data_ml"}),
    "day2": ("Backend Engineer", {"dropped_at": on_day(23, 30), "family": "software"}),
    "day_closed": ("Frontend Engineer", {"dropped_at": on_day(12), "closed_at": on_day(12, days=3)}),
    "day_private": ("Data Engineer", {"dropped_at": on_day(10), "public": False}),
    "day_before": ("Data Engineer", {"dropped_at": on_day(23, 59, days=-1)}),
    "day_after": ("Data Engineer", {"dropped_at": on_day(0, 1, days=1)}),
    "old_closed": ("Software Engineer", {"dropped_at": ago(48), "closed_at": ago(24)}),
    "two_months": ("Payroll Specialist", {"dropped_at": ago(24 * 60)}),
    "four_months": ("Payroll Specialist", {"dropped_at": ago(24 * 120)}),
    "private2": ("Software Engineer", {"public": False, "level": "entry"}),
}


def seed(pg) -> dict[str, int]:
    """Insert SEED as appa_poller and rebuild the word list; returns name -> job id."""
    ids: dict[str, int] = {}
    with pg.connect("poller") as c:
        for i, (name, (title, f)) in enumerate(SEED.items()):
            f = dict(f)
            if isinstance(f.get("deadline"), int):
                f["deadline"] = (NOW.astimezone(NY) + timedelta(days=f["deadline"])).date()
            if "repost_of" in f:
                f["repost_of"] = ids[f["repost_of"]]
            row = {
                "key": f"t:{name}",
                "company": f"Company {i % 7}",
                "company_norm": norm_company(f"Company {i % 7}"),
                "title": title,
                "title_norm": search_text(title),
                "url": f"https://boards.example.com/{name}",
                "public": True,
                "dropped_at": ago(2 + i / 100),
                **f,
            }
            row["levels"] = [row.get("level", "unconfirmed")]
            cols = list(row)
            q = psycopg.sql.SQL("INSERT INTO jobs ({}) VALUES ({}) RETURNING id").format(
                psycopg.sql.SQL(", ").join(psycopg.sql.Identifier(k) for k in cols),
                psycopg.sql.SQL(", ").join(psycopg.sql.Placeholder() * len(cols)),
            )
            ids[name] = c.execute(q, [row[k] for k in cols]).fetchone()["id"]
        refresh_words(c)
        c.commit()
    return ids


@pytest.fixture
def board(pg):
    """The seeded board, and a function searching it as appa_web."""
    ids = seed(pg)
    names = {v: k for k, v in ids.items()}
    conn = pg.connect("web")

    def search(**kw):
        """Run find() as appa_web; returns (names of jobs in order, page)."""
        page = find(conn, Query(**kw))
        return [names[j["id"]] for j in page.jobs], page

    search.conn = conn
    search.ids = ids
    yield search
    conn.close()


def exact(got: list[str], page) -> set[str]:
    """The results that matched the title words (not only close matches)."""
    return {n for n, j in zip(got, page.jobs, strict=True) if not j["close_match"]}


def everything(search, **kw) -> list[str]:
    """Every result, following cursors."""
    out, cursor = [], None
    while True:
        got, page = search(cursor=cursor, **kw)
        out += got
        cursor = page.next_cursor
        if not cursor:
            return out


# ---- typos and aliases ------------------------------------------------------------------------------

FDE = {"fde1", "fde2", "fde3"}


@pytest.mark.parametrize(
    "q",
    [
        "Forward Deployed Engineer",
        "FDE",
        "fde",
        "fwd deployed engineer",
        "foward deployed enginer",
        "forward deployd engineer",
    ],
)
def test_every_way_of_writing_fde_finds_fde_jobs(board, q):
    got, page = board(q=q)
    assert exact(got, page) == FDE  # the closed and the private one never appear
    assert "fde_closed" not in got and "fde_private" not in got
    assert "sol1" not in exact(got, page)  # related roles are never merged in
    assert "solutions engineer" in page.reading.related


def test_typo_reading_says_what_it_fixed(board):
    _, page = board(q="foward deployed enginer")
    assert page.reading.corrections["foward"] == ["forward"]
    assert "foward -> forward" in page.reading.summary


def test_missing_words_are_fixed_common_ones_are_not(board):
    from appa.search.engine import corrections

    with board.conn.transaction():
        assert corrections(board.conn, ("softwar", "deployd")) == {"deployd": ["deployed"], "softwar": ["software"]}
        assert corrections(board.conn, ("software", "barista")) == {}  # words in titles are left alone
        assert corrections(board.conn, ("fde", "ml", "c++")) == {}  # aliases, short words, symbols: never


def test_rare_word_next_to_a_far_more_common_one_is_a_typo(pg, board, monkeypatch):
    from appa.search.engine import corrections

    with pg.connect("poller") as c:  # a real title with the typo in it, so "enginer" exists but is rare
        c.execute(
            "INSERT INTO jobs (key, company, company_norm, title, title_norm, url, public, dropped_at)"
            " VALUES ('t:typo', 'X', 'x', 'Software Enginer', 'software enginer', 'https://x.example/1', true, now())"
        )
        refresh_words(c)
        c.commit()
    with board.conn.transaction():
        assert corrections(board.conn, ("enginer",)) == {}  # engineer isn't 50x as common in this small set
    monkeypatch.setattr(engine, "RATIO", 5)
    with board.conn.transaction():
        assert corrections(board.conn, ("enginer",)) == {"enginer": ["engineer"]}
    got, page = board(q="foward deployed enginer")
    assert "engineer" in page.reading.corrections["enginer"]


@pytest.mark.parametrize(
    "q,want",
    [
        ("swe", {"swe1", "swe2", "swe3", "swe4", "swe5", "swe6", "swe_backfill", "swe_repost", "fde2"}),
        ("rn", {"rn1", "rn2"}),
        ("registered nurse", {"rn1", "rn2"}),
        ("acct", {"acct1", "acct2"}),
        ("pm", {"pm1", "pm2", "pm3"}),
        ("ml engineer", {"ml1", "ml2"}),
        ("full stack", {"fs1", "fs2"}),
        ("c++", {"cpp"}),
        ("sre", {"sre1"}),
    ],
)
def test_aliases(board, q, want):
    got, page = board(q=q + " ")
    assert exact(got, page) == want


def test_prefix_while_typing(board):
    got, _ = board(q="mechan")
    assert got[0] == "mech"


# ---- level words ------------------------------------------------------------------------------------


def test_level_words_filter_instead_of_matching(board):
    got, page = board(q="new grad software engineer")
    assert page.reading.levels == ("new_grad",)
    assert exact(got, page) == {"fde2", "swe2"}
    assert {j["level"] for j in page.jobs} == {"new_grad"}  # level new_grad and a software engineer title


def test_intern_does_not_find_internal(board):
    got, _ = board(q="intern")
    assert set(got) == {"swe4", "intern1"} and "audit" not in got


def test_level_chip_can_be_removed(board):
    got, page = board(q="junior data analyst", use_level_words=False)
    assert exact(got, page) == {"da2"}
    got, page = board(q="junior data analyst")
    assert exact(got, page) == {"da1", "da2"}  # junior means level entry, both are


def test_level_words_add_to_level_toggles(board):
    got, _ = board(q="intern", levels="senior")
    assert set(got) == {"swe4", "intern1", "swe3", "swe6"}  # typing "intern" adds interns to the senior toggle


# ---- filters ----------------------------------------------------------------------------------------


def test_filters(board):
    assert set(board(q="software engineer", sponsorship="yes")[0]) == {"swe1", "swe3"}
    assert set(board(workplace="remote,hybrid")[0]) == {"swe1", "swe2", "design"}
    assert set(board(country="US")[0]) == {"swe1", "rn1", "rn2"}
    assert set(board(region="NY")[0]) == {"rn1", "rn2"}  # rn2 is in San Francisco and New York
    assert board(region="CA")[0] == ["rn2"]
    assert set(board(job_type="part_time")[0]) == {"teach", "barista"}
    assert set(board(family="healthcare")[0]) == {"rn1", "rn2"}
    assert set(board(salary_min=110000)[0]) == {"ml1", "ml2"}
    assert set(board(salary_min=130000)[0]) == {"ml1"}
    assert board(deadline_within=7)[0] == ["acct1"]
    assert board(citizenship="required")[0] == ["da1"]
    assert board(clearance="required")[0] == ["da2"]
    assert set(board(levels="intern")[0]) == {"swe4", "intern1"}


def test_place_finds_a_job_in_every_place_it_lists(board):
    assert set(board(place="US-NY/New York")[0]) == {"rn1", "rn2"}
    assert board(place="US-CA/San Francisco")[0] == ["rn2"]
    assert set(board(place="US-CA,US-NY")[0]) == {"rn1", "rn2"}  # any of them
    assert board(place="GB/London")[0] == []
    assert set(board(place="US-NY/New York", region="CA")[0]) == {"rn2"}  # both filters hold


def test_hide_reposts(board):
    assert "swe_repost" in board(q="software engineer i")[0]
    got, page = board(q="software engineer i", hide_reposts=True)
    assert "swe_repost" not in got and "swe1" in got
    assert next(j for j in board(q="software engineer i")[1].jobs if j["reposted"])["id"] == board.ids["swe_repost"]


# ---- windows ----------------------------------------------------------------------------------------


def test_live_windows_show_by_drop_time_and_hide_closed(board):
    one = set(board(window="1d")[0])
    assert "fde1" in one and "fde3" not in one and "fde_closed" not in one and "swe_backfill" not in one
    three = set(board(window="3d")[0])
    assert {"fde3", "swe3"} <= three and "swe4" not in three and "old_closed" not in three
    seven = set(board(window="7d")[0])
    assert {"swe4", "swe5"} <= seven and "swe6" not in seven
    assert "swe6" in board(window="30d", q="staff")[0]


def test_three_months_and_this_month(board):
    ninety = set(board(window="90d", q="payroll")[0])
    assert ninety == {"two_months"}
    assert set(board(window="all", q="payroll")[0]) == {"two_months", "four_months"}
    month_start = NOW.astimezone(NY).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month = set(board(window="month")[0])
    assert "fde1" in month or ago(2) < month_start  # dropped 2 hours ago: this month unless the month just began
    assert "four_months" not in month and "two_months" not in month and "swe_backfill" not in month


def test_a_past_month_includes_jobs_that_closed_since(board):
    got, page = board(window=DAY.isoformat()[:7])
    assert {"day1", "day2", "day_closed"} <= set(got)
    assert "four_months" not in got and "swe_backfill" not in got
    assert any(j["closed"] for j in page.jobs)


def test_this_week_and_a_range_of_days(board):
    week_start = (NOW.astimezone(NY) - timedelta(days=NOW.astimezone(NY).weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    week = set(board(window="week")[0])
    assert "fde1" in week or ago(2) < week_start
    assert "two_months" not in week and "swe_backfill" not in week
    before, after = DAY - timedelta(days=1), DAY + timedelta(days=1)
    got = set(board(window=f"{before.isoformat()}..{after.isoformat()}")[0])
    assert {"day1", "day2", "day_closed", "day_before", "day_after"} <= got
    assert set(board(window=f"{DAY.isoformat()}..{DAY.isoformat()}")[0]) == {"day1", "day2", "day_closed"}


def test_a_job_open_to_several_levels_shows_under_each(board, pg):
    with pg.connect("poller") as c:
        c.execute(
            "UPDATE jobs SET level = 'any', levels = ARRAY['new_grad','entry','mid','senior'] WHERE id = %s",
            (board.ids["ai1"],),
        )
    for level in ("new_grad", "entry", "mid", "senior"):
        assert "ai1" in board(levels=level)[0]
    assert "ai1" not in board(levels="intern")[0]


def test_a_past_day_includes_jobs_that_closed_since(board):
    got, page = board(window=DAY.isoformat())
    assert got == ["day2", "day_closed", "day1"]  # newest first; New York's day, not UTC's
    assert [j["closed"] for j in page.jobs] == [False, True, False]


def test_no_window_shows_live_jobs_with_undated_ones_last(board):
    got = everything(board)
    assert got[-1] == "swe_backfill"
    assert "old_closed" not in got and "day_closed" not in got
    assert not {"fde_private", "day_private", "private2"} & set(got)


# ---- pagination -------------------------------------------------------------------------------------


def test_pages_walk_everything_once_in_order(board):
    whole, page = board(limit=50)
    assert page.next_cursor is None and page.total_estimate == len(whole)
    for size in (1, 7, 13):
        assert everything(board, limit=size) == whole


def test_pages_with_a_query(board):
    assert everything(board, q="engineer", limit=3) == board(q="engineer")[0]


def test_numbered_pages_give_the_same_jobs_as_following_the_cursor(board):
    """Every page size, so some page starts in the dated jobs, ends in the undated ones, or starts among them."""
    for kw in ({}, {"window": "30d"}, {"q": "engineer"}):
        whole, page = board(**kw)
        assert page.next_cursor is None
        for limit in range(1, len(whole) + 1):
            for number in range(1, len(whole) // limit + 2):
                got, page = board(limit=limit, page=number, **kw)
                start = (number - 1) * limit
                assert got == whole[start : start + limit], (kw, limit, number)
                assert (page.next_cursor is not None) == (start + limit < len(whole))
                assert page.total_estimate == len(whole)


def test_a_bad_cursor_is_refused(board):
    with pytest.raises(BadQuery):
        board(cursor="bm90IGEgY3Vyc29y")


def test_last_page_has_no_cursor(board):
    _, page = board(q="barista")
    assert page.next_cursor is None and page.total_estimate == 1


# ---- facets -----------------------------------------------------------------------------------------


def test_facets_count_each_value_ignoring_their_own_filter(board):
    f = facets(board.conn, Query(q="software engineer", workplace="remote"))
    # Workplace ignores the workplace filter: every software engineer job, split by workplace.
    assert f["workplace"]["remote"] == 1 and f["workplace"]["hybrid"] == 1
    # Level obeys the workplace filter: only the one remote software engineer job.
    assert f["level"]["entry"] == 1 and f["level"]["senior"] == 0
    assert set(f) == {"level", "family", "sponsorship", "workplace", "job_type"}


def test_facets_match_find(board):
    q = dict(family="finance_accounting")
    f = facets(board.conn, Query(**q))
    got, _ = board(**q)
    assert sum(f["level"].values()) == len(got)
    assert f["family"]["healthcare"] == 2  # ignoring its own filter
    assert sum(f["family"].values()) == len(everything(board))


def test_facets_never_count_private_or_closed(board):
    f = facets(board.conn, Query())
    assert sum(f["level"].values()) == len(everything(board))


# ---- safety -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "q", ["'; DROP TABLE jobs; --", "a & | ! ( ) :* <->", "\\x00", "nul\x00byte", "%s %(x)s {}", "' OR 1=1 --"]
)
def test_hostile_queries_are_just_words(board, q):
    got, page = board(q=q)
    assert isinstance(got, list)
    assert board(q="barista")[0] == ["barista"]  # the table is still there


def test_a_page_is_plain_data(board):
    import dataclasses
    import json

    _, page = board(q="fde")
    json.dumps(dataclasses.asdict(page))  # the API can serve it as is


def test_only_numbered_pages_skip_rows_and_never_many():
    """Skipping rows costs more the further it goes, so numbered pages stop where the count does; cursors never skip."""
    import inspect

    from appa.search.query import MAX_LIMIT, MAX_PAGE, encode_cursor

    assert MAX_PAGE * MAX_LIMIT <= engine.COUNT_CAP
    assert inspect.getsource(engine).upper().count("OFFSET") == 1  # in _select, with find()'s bounded skip
    with pytest.raises(BadQuery):
        Query(page=MAX_PAGE + 1)
    with pytest.raises(BadQuery):
        Query(page=2, cursor=encode_cursor(None, 7))


def test_results_carry_facts_only(board):
    _, page = board(q="barista")
    job = page.jobs[0]
    assert "text" not in job and job["url"].startswith("https://")
    assert isinstance(job["dropped_at"], str)


# ---- the word list ----------------------------------------------------------------------------------


def test_refresh_words_counts_public_live_titles(pg, board):
    with pg.connect("web") as c:
        words = {r["word"]: r["ndoc"] for r in c.execute("SELECT word, ndoc FROM title_words")}
    assert words["forward"] == 2  # fde1, fde2; not the closed or private ones
    assert words["engineer"] >= 10 and "auditor" in words


def test_web_cannot_rebuild_the_word_list(board):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        refresh_words(board.conn)
