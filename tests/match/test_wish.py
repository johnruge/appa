"""What someone says they want, read as they mean it."""

import time

import pytest

from appa.match import wish


@pytest.mark.parametrize(
    ("said", "wanted"),
    [
        ("ML engineer, data analyst or CI/CD engineer; ,", ["ML engineer", "data analyst", "CI/CD engineer"]),
        ("the, and", []),
        ("OR nurse, ICU or OR nurse", ["OR nurse", "ICU", "OR nurse"]),  # an operating room nurse
        ("it support but it has to be fun", ["IT support"]),
        ("finance, I enjoy it", ["finance"]),
        ("I would love a job as a personal banker", ["personal banker"]),
        # words that many texts have, and that are a job's name beside another
        ("social work", ["social work"]),
        ("customer experience", ["customer experience"]),
        ("a full stack engineer at a small company", ["full stack engineer"]),
        ("team lead", ["team lead"]),
        ("new grad RN", ["new grad RN"]),
        # what the filters are for: place, pay, hours, workplace, visas, level
        ("remote", []),
        ("customer service remote ok", ["customer service"]),
        ("remote sensing analyst", ["remote-sensing analyst"]),
        ("social work, full time, on-site or work from home", ["social work"]),
        ("nurse, small company, visa sponsorship, no weekends or nights", ["nurse"]),
        ("nurse, $25/hour", ["nurse"]),
        ("software engineer paying at least $100,000 or 120k+", ["software engineer"]),
        ("401k administrator", ["401k administrator"]),
        ("warehouse, 2nd shift", ["warehouse"]),
        ("data analyst, entry level", ["data analyst"]),
        ("entry level", ["entry level"]),
        # places
        ("software engineer in Chicago", ["software engineer"]),
        ("Chicago data analyst", ["data analyst"]),
        ("registered nurse Dallas TX", ["registered nurse"]),
        ("teacher boston ma", ["teacher"]),
        ("software engineer, NYC or the bay area", ["software engineer"]),
        ("cook in Austin or Dallas, Texas", ["cook"]),
        ("nurse in Mobile, AL", ["nurse"]),
        ("nurse, Akron", ["nurse"]),
        ("job in finance in New York", ["finance"]),
        ("something in media in New York", ["media"]),
        ("medical assistant, Boston, MA", ["medical assistant"]),
        # letters and words that are also a state, a town or a country
        ("nurse, PA", ["nurse", "PA"]),
        ("Medical Assistant (MA)", ["Medical Assistant (MA)"]),
        ("AP/AR", ["AP/AR"]),
        ("nurse in OR", ["nurse OR"]),
        ("new grad pa", ["new grad pa"]),
        ("US tax accountant", ["tax accountant"]),
        ("mobile developer, reading specialist, baker", ["mobile developer", "reading specialist", "baker"]),
        # a "no" that isn't about the job
        ("no experience software engineer", ["software engineer"]),
        ("no experience needed for data entry, no degree", ["data entry"]),
        ("can't relocate, nurse, don't care where", ["nurse"]),
        ("not only software", ["software"]),
        ("software engineer, if not then data analyst", ["software engineer", "data analyst"]),
    ],
)
def test_what_someone_wants(said, wanted):
    got, unwanted = wish.read(said)
    assert [wish.plain(p) for p in got] == wanted
    assert set(unwanted) <= {"weekends", "nights"}


@pytest.mark.parametrize(
    ("said", "wanted", "unwanted"),
    [
        ("software engineer, no sales", ["software engineer"], ["sales"]),
        ("no sales or marketing", [], ["sales", "marketing"]),
        ("neither sales nor retail", [], ["sales", "retail"]),
        ("anything but sales", [], ["sales"]),
        ("something that isn't sales", [], ["sales"]),
        ("nothing in sales", [], ["in sales"]),
        ("customer success not support", ["customer success"], ["support"]),
        ("I like data. No cold calling!", ["I like data"], ["cold calling"]),
        ("not sales but marketing", ["marketing"], ["sales"]),
        # more of the same, or what they want instead? It counts as neither
        ("graphic designer, no sales, retail or food", ["graphic designer"], ["sales"]),
        ("no weekends, nurse or medical assistant", ["nurse", "medical assistant"], ["weekends"]),
        ("sales engineer, no sales", ["sales engineer"], []),  # what they want comes first
        ("I don't mind sales", [], []),
    ],
)
def test_what_someone_does_not_want(said, wanted, unwanted):
    assert wish.read(said) == (wanted, unwanted)


def test_only_so_many_are_read():
    assert len(wish.read(", ".join(f"job{i}" for i in range(20)))[0]) == wish.MOST


@pytest.mark.parametrize(
    "piece",
    ["no ", "in ", " in the", "in a ", ", ", "or ", " " * 20, "a, MA ", "any x but ", "it ", "San ", "A TX", "9,", "$1", "no any ", "work "],
)  # fmt: skip
def test_an_odd_wish_is_read_at_once(piece):
    wish.read("warm up")  # reads the list of towns
    began = time.perf_counter()
    wish.read((piece * 200)[:200])
    assert time.perf_counter() - began < 0.1
