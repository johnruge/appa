"""Job IDs for any site: link patterns, page structured data, verified AI reads, IDs you or
your agent provide, and IDs in your own notes."""

from __future__ import annotations

import pytest

from appa.core.jobid import clean_id, ids_in_text, resolve_key, verified
from appa.sources.page_ids import find_in_page


@pytest.mark.parametrize(
    "raw,ok",
    [
        ("R-12345", "r-12345"),
        ("JR-2026-0042", "jr-2026-0042"),
        ("1234567", "1234567"),
        ("engineer", None),
        ("2027", None),
        ("", None),
        ("<script>", None),
    ],
)
def test_clean_id(raw, ok):
    assert clean_id(raw) == ok


def test_resolve_key_scopes():
    assert resolve_key("https://job-boards.greenhouse.io/hooli/jobs/123", "999") == "greenhouse:123"  # link wins
    assert resolve_key("https://careers.acme.example/jobs/software-engineer", "R-77") == "careers.acme.example:r-77"
    assert resolve_key(None, "10567489", "amazon (audible)") == "co:amazon:10567489"
    assert resolve_key("https://careers.acme.example/jobs/software-engineer") is None


def test_verified_needs_the_exact_id_on_the_page():
    page = "Software Engineer · Requisition R-12345 · Chicago"
    assert verified("R-12345", "https://x.example/job", page)
    assert not verified("R-1234", "https://x.example/job", page)  # partial match isn't enough
    assert not verified("R-99999", "https://x.example/job", page)  # invented


PAGE_LD = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@type":"JobPosting","title":"SWE","identifier":{"@type":"PropertyValue","name":"Acme","value":"REQ-4410"}}
</script></head><body>x</body></html>"""


def test_page_structured_data():
    assert find_in_page("https://careers.acme.example/x", PAGE_LD) == ("req-4410", "page:json-ld")
    canon = '<link rel="canonical" href="https://www.amazon.jobs/en/jobs/10583340/sde">'
    assert find_in_page("https://amazon.example/share", canon) == ("10583340", "page:canonical")
    attr = '<div data-job-id="88123">apply</div>'
    assert find_in_page("https://x.example/j", attr) == ("88123", "page:attribute")
    assert find_in_page("https://x.example/j", "<p>no id here</p>") == (None, None)


def test_ids_in_your_notes():
    assert ids_in_text("amazon (10567489)") == ["10567489"]
    assert ids_in_text("Job ID 14930. New College Grad role") == ["14930"]
    assert ids_in_text("Requisition 2026-127949; full-time") == ["2026-127949"]
    assert ids_in_text("Requisition JR-259943. User supplied confirmation") == ["jr-259943"]
    assert ids_in_text("graduating 2027, 3 years") == []


@pytest.mark.parametrize(
    "url,key",
    [
        ("https://job-boards.greenhouse.io/hooli/jobs/1000001/application", "greenhouse:1000001"),
        ("https://www.initrode.example/company/careers?gh_jid=2000001", "greenhouse:2000001"),
        (
            "https://apply.careers.microsoft.com/candidate/login?domain=microsoft.com&pid=1111111111111111&next=%2F",
            "apply.careers.microsoft.com:1111111111111111",
        ),
        (
            "https://apply.careers.microsoft.com/careers/job/2222222222222222",
            "apply.careers.microsoft.com:2222222222222222",
        ),
        (
            "https://acme.wd1.myworkdayjobs.com/en-US/AcmeCareers/job/Software-Engineer-I_JR-123456",
            "acme.wd1.myworkdayjobs.com:jr-123456",
        ),
        ("https://acme.wd1.myworkdayjobs.com/en-US/External/jobTasks/completed/application", None),
        ("https://www.amazon.jobs/en/jobs/10000001/software-development-engineer-2027", "amazon.jobs:10000001"),
        ("https://careers-acme.icims.com/jobs/123456/associate-software-engineer/job", "careers-acme.icims.com:123456"),
        ("https://jobs.acme.example/job/-/-/12345/98765432100", "jobs.acme.example:98765432100"),
        ("https://www.linkedin.com/jobs/view/4000000001/", "linkedin.com:4000000001"),
        ("https://www.acme.example/jobs/654321-en_US_TEAM/Associate-Software-Engineer", "acme.example:654321"),
        (
            "https://jobs.acme.example/positions/0123456789abcdef01234567/apply",
            "jobs.acme.example:0123456789abcdef01234567",
        ),
        ("https://careers.globex.example/applications/dashboard", None),
        ("https://example.com/careers/new-grad/2027", None),
        (None, None),
    ],
)
def test_job_key(url, key):
    from appa.core.jobid import job_key

    assert job_key(url) == key
