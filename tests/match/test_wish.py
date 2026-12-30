"""What someone says they want, read as they mean it."""

import time

import pytest

from appa.match import wish


@pytest.mark.parametrize(
    ("said", "wanted", "unwanted"),
    [
        ("ML engineer, data analyst or CI/CD engineer; ,", ["ML engineer", "data analyst", "CI/CD engineer"], []),
        ("the, and", [], []),
        ("OR nurse, ICU or OR nurse", ["OR nurse", "ICU", "OR nurse"], []),  # an operating room nurse
        ("finance, I enjoy it", ["finance"], []),
        ("it support but it has to be fun", ["IT support"], []),
        # what they don't want
        ("software engineer, no sales", ["software engineer"], ["sales"]),
        ("no sales or marketing", [], ["sales", "marketing"]),
        ("neither sales nor retail", [], ["sales", "retail"]),
        ("anything but sales", [], ["sales"]),
        ("customer success not support", ["customer success"], ["support"]),
        ("I like data. No cold calling!", ["I like data"], ["cold calling"]),
        ("not only software", ["not only software"], []),
        ("no experience needed, no degree", [], []),
        # what the filters are for
        ("remote", [], []),
        ("social work, full time, remote is fine", ["social work"], []),
        ("nurse, small company, visa sponsorship", ["nurse"], []),
        # places
        ("software engineer in Chicago", ["software engineer"], []),
        ("software engineer, NYC or the bay area", ["software engineer"], []),
        ("engineer, Austin or Dallas, Texas", ["engineer"], []),
        ("HR in houston tx", ["HR"], []),
        ("medical assistant, Boston, MA", ["medical assistant"], []),
        ("MA", ["MA"], []),  # without a town, a medical assistant
        ("nurse, PA", ["nurse", "PA"], []),
        ("marketing in healthcare", ["marketing in healthcare"], []),
        ("baker, media", ["baker", "media"], []),  # also towns
    ],
)
def test_a_wish(said, wanted, unwanted):
    assert wish.read(said) == (wanted, unwanted)


@pytest.mark.parametrize(
    ("part", "read"),
    [
        ("would love to work as a personal banker", "personal banker"),
        ("full stack engineer at a small company", "full stack engineer"),
        ("new grad RN", "new grad RN"),
        ("remote-sensing analyst", "remote-sensing analyst"),
        ("CI/CD engineer", "CI/CD engineer"),
    ],
)
def test_the_model_reads_only_what_kind_of_job_it_is(part, read):
    assert wish.plain(part) == read


def test_only_so_many_are_read():
    assert len(wish.read(", ".join(f"job{i}" for i in range(20)))[0]) == wish.MOST


@pytest.mark.parametrize(
    "piece", ["no ", "in ", " in the", "in a ", ", ", "or ", " " * 20, "a, MA ", "any x but ", "it ", "San "]
)
def test_an_odd_wish_is_read_at_once(piece):
    began = time.perf_counter()
    wish.read((piece * 200)[:200])
    assert time.perf_counter() - began < 0.2
