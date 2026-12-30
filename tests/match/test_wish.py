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
        ("im a nurse", ["nurse"]),
        ("ICU, ER, or OR nurse", ["ICU", "ER", "OR nurse"]),
        ("want to go into marketing", ["marketing"]),
        ("OR or ER nurse", ["OR", "ER nurse"]),
        ("C++, Go, Rust", ["C++", "Go", "Rust"]),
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
        ("teacher in MA or CT", ["teacher"]),
        ("nurse in ct, ma, or ri", ["nurse"]),
        ("teacher in MA, OR nurse", ["teacher", "OR nurse"]),
        ("I want to work in PR", ["PR"]),
        ("marketing, nj or ny", ["marketing"]),
        ("nurse, ME", ["nurse"]),
        ("ME or EE, UT technician", ["mechanical engineer", "EE", "UT technician"]),
        ("entry level ME", ["entry level mechanical engineer"]),
        ("Engineering CO-OP", ["Engineering CO-OP"]),
        ("non-CDL driver, non destructive testing", ["non-CDL driver", "non-destructive testing"]),
        ("something non-technical", []),
        ("non sales role in tech", ["tech"]),
        ("new grad pa", ["new grad pa"]),
        ("US tax accountant", ["tax accountant"]),
        ("mobile developer, reading specialist, baker", ["mobile developer", "reading specialist", "baker"]),
        # a "no" that isn't about the job
        ("no experience software engineer", ["software engineer"]),
        ("no experience needed for data entry, no degree", ["data entry"]),
        ("can't relocate, nurse, don't care where", ["nurse"]),
        ("not only software", ["software"]),
        ("software engineer, if not then data analyst", ["software engineer", "data analyst"]),
        ("help desk, no IT experience", ["help desk"]),
        ("no experience in nursing but want to be a CNA", ["CNA"]),
        ("no experience in sales looking for marketing", ["marketing"]),
        ("don't care about pay just want to be a teacher", ["teacher"]),
        ("can't lift heavy, warehouse or driver", ["warehouse", "driver"]),
        ("no certs, it support or help desk", ["IT support", "help desk"]),
        ("no 12 hour shifts, rn or lpn", ["rn", "lpn"]),
        ("dont mind travel software engineer", ["software engineer"]),
        ("dont mind getting dirty, mechanic", ["mechanic"]),
        ("not picky, warehouse or retail", ["warehouse", "retail"]),
    ],
)
def test_what_someone_wants(said, wanted):
    assert [wish.plain(p) for p in wish.read(said)] == wanted


@pytest.mark.parametrize(
    ("said", "wanted"),
    [
        ("software engineer, no sales", ["software engineer"]),
        ("no sales or marketing", []),
        ("neither sales nor retail", []),
        ("anything but sales", []),
        ("something that isn't sales", []),
        ("I don't want to do sales", []),
        ("I don't want to go into sales", []),
        ("any entry level job but sales", ["any entry level job"]),
        ("any location is fine but software engineering only", ["software engineering only"]),
        ("i no longer want to be a nurse, medical coding", ["medical coding"]),
        ("not super interested in sales, marketing", ["marketing"]),
        ("customer success not support", ["customer success"]),
        ("I like data. No cold calling!", ["I like data"]),
        # and where the wish goes on
        ("not sales but marketing", ["marketing"]),
        ("no sales just marketing", ["just marketing"]),
        ("open to anything but prefer nursing", ["prefer nursing"]),
        ("no sales, data analyst, remote or hybrid", ["data analyst"]),
        ("no sales, looking for marketing or HR", ["looking for marketing", "HR"]),
        ("no weekends, nurse or medical assistant", ["nurse", "medical assistant"]),
        ("nurse, no nights, weekends, or holidays", ["nurse"]),
        # more of the same, or what they want instead? Then the résumé decides
        ("graphic designer, no sales, retail or food", ["graphic designer"]),
    ],
)
def test_what_someone_says_no_to_is_not_a_wish(said, wanted):
    assert wish.read(said) == wanted


def test_only_so_many_are_read():
    assert len(wish.read(", ".join(f"job{i}" for i in range(20)))) == wish.MOST


@pytest.mark.parametrize(
    "piece",
    ["no ", "in ", " in the", "in a ", ", ", "or ", " " * 20, "a, MA ", "any x but ", "it ", "San ", "A TX", "9,", "$1", "no any ", "work "],
)  # fmt: skip
def test_an_odd_wish_is_read_at_once(piece):
    wish.read("warm up")  # reads the list of towns
    began = time.perf_counter()
    wish.read((piece * 200)[:200])
    assert time.perf_counter() - began < 0.1
