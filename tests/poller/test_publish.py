"""Who may see a job: only jobs from sources we may show, linking to the employer's own page."""

import pytest
from pollhelp import add_board, add_list, gh, jobs, read

from appa.feeds import Listing
from appa.poller import describe, publish

TEXT = "Help the team with its reports."  # a job is shown only once it is read, so these tests give each one text


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/123",
        "https://jobright.ai/jobs/info/abc",
        "https://simplify.jobs/p/abc",
        "https://www.indeed.com/viewjob?jk=1",
        "https://www.glassdoor.com/job-listing/x",
        "https://www.ziprecruiter.com/c/x",
    ],
)
def test_aggregator_links_are_never_employer_links(url):
    assert not publish.employer_link(url)
    assert not publish.employer_link(url, "greenhouse")  # not even when a board read returned it


@pytest.mark.parametrize(
    "url",
    [
        "https://job-boards.greenhouse.io/acme/jobs/1",
        "https://jobs.lever.co/acme/0b1c2d3e-0000-4000-8000-000000000000",
        "https://jobs.ashbyhq.com/acme/0b1c2d3e-0000-4000-8000-000000000000",
        "https://acme.wd5.myworkdayjobs.com/en-US/External/job/NYC/Engineer_R1",
        "https://careers-acme.icims.com/jobs/1234/job",
    ],
)
def test_ats_links_are_employer_links(url):
    assert publish.employer_link(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.wd5.myworkdayjobs.com/en-US/Internal_Careers/job/NYC/Engineer_R1",
        "https://acme.wd1.myworkdayjobs.com/AcmePrivate/job/x_R2",
        "https://acme.wd1.myworkdayjobs.com/Employee_Conversion/job/x_R3",
    ],
)
def test_internal_workday_sites_are_never_public(url):
    assert publish.internal_workday(url)
    assert not publish.employer_link(url)


def test_an_unknown_careers_host_counts_only_from_the_employers_board():
    url = "https://careers.acme.example/jobs/42"
    assert not publish.employer_link(url)
    assert publish.employer_link(url, "fakeats")
    assert not publish.employer_link(url, "jsearch_rapidapi")  # a job API is not the employer


def _list_job(poller, pg, lst, listing, public_use="allowed"):
    """Read one listing from a list with the given terms; returns the saved job."""
    sid = add_list(pg, public_use=public_use)
    lst.rows = [listing]
    read(poller, sid)
    return jobs(pg)[listing.key]


def test_an_allowed_list_with_an_ats_link_is_public(poller, pg, lst):
    assert _list_job(poller, pg, lst, gh(1, description=TEXT))["public"]


def test_an_allowed_list_with_an_aggregator_link_is_not(poller, pg, lst):
    x = Listing(
        company="Acme", title="Analyst", url="https://www.linkedin.com/jobs/view/987654", location="New York, NY",
        description=TEXT,
    )  # fmt: skip
    assert not _list_job(poller, pg, lst, x)["public"]


@pytest.mark.parametrize("use", ["discovery_only", "forbidden"])
def test_lists_we_may_not_show_never_publish(poller, pg, lst, use):
    assert not _list_job(poller, pg, lst, gh(1, description=TEXT), use)["public"]


def test_a_forbidden_board_never_publishes(poller, pg, board):
    sid = add_board(pg, public_use="forbidden")
    board.jobs["acme"] = [gh(1, description=TEXT)]
    read(poller, sid)
    assert not jobs(pg)["greenhouse:1"]["public"]


def test_a_private_job_becomes_public_when_an_allowed_board_lists_it(poller, pg, lst, board):
    assert not _list_job(poller, pg, lst, gh(77, description=TEXT), "discovery_only")["public"]
    b = add_board(pg)
    board.jobs["acme"] = [gh(77, description=TEXT)]
    read(poller, b)
    assert jobs(pg)["greenhouse:77"]["public"]


def test_a_job_is_shown_as_soon_as_its_own_text_is_read(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, description=TEXT), gh(2)]
    read(poller, sid)
    assert {k: j["public"] for k, j in jobs(pg).items()} == {"greenhouse:1": True, "greenhouse:2": False}
    board.texts[gh(2).url] = TEXT
    assert poller.describe_queue() == 1
    assert jobs(pg)["greenhouse:2"]["public"]
    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1, title="Analyst"), gh(2)]  # a read without the text doesn't take it away
    read(poller, sid)
    assert all(j["public"] for j in jobs(pg).values())


def test_a_hidden_job_is_asked_for_again_every_week(poller, pg, board, clock):
    """Half a day of trouble at an employer's site must not hide its jobs for good."""
    board.jobs["acme"] = [gh(1)]
    read(poller, add_board(pg))
    for _ in range(poller.settings.describe_tries):
        poller.describe_queue()
        clock.advance(hours=17)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, add_board(pg, slug="other"))
    clock.advance(days=2)
    board.texts[gh(1).url] = TEXT
    assert poller.describe_queue() == 0 and not jobs(pg)["greenhouse:1"]["public"]  # not before the week is over
    clock.advance(days=5)
    assert poller.describe_queue() == 1 and jobs(pg)["greenhouse:1"]["public"]


def test_new_tries_that_come_during_a_pass_are_not_taken_back_by_it(poller, pg, board, lst, monkeypatch):
    lst.rows = [gh(1)]
    read(poller, add_list(pg, public_use="discovery_only"))
    [claimed] = describe.due(poller.pool, poller.settings, poller.clock())  # a pass takes it: no list can fetch it...
    board.jobs["acme"] = [gh(1)]
    read(poller, add_board(pg))  # ...and meanwhile the job's own board turns up
    describe.describe_one(poller.pool, claimed, poller.settings, poller.clock())
    board.texts[gh(1).url] = TEXT
    assert poller.describe_queue() == 1 and jobs(pg)["greenhouse:1"]["public"]


def test_a_job_whose_text_could_not_be_fetched_is_shown_when_its_board_gives_it(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1)]
    read(poller, sid)
    for _ in range(poller.settings.describe_tries):
        poller.describe_queue()
        clock.advance(days=1)
    assert not jobs(pg)["greenhouse:1"]["public"]
    board.jobs["acme"] = [gh(1, description=TEXT)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:1"]["public"]


def test_internal_workday_jobs_stay_private_even_from_the_board(poller, pg, board):
    sid = add_board(pg)
    url = "https://acme.wd5.myworkdayjobs.com/en-US/InternalCareers/job/NYC/Engineer_R1"
    board.jobs["acme"] = [Listing(company="Acme", title="Engineer", url=url, location="New York, NY", description=TEXT)]
    read(poller, sid)
    assert [j["public"] for j in jobs(pg).values()] == [False]


def test_no_public_job_points_at_an_aggregator(poller, pg, lst, board):
    sid = add_list(pg)
    lst.rows = [
        gh(1, description=TEXT),
        *(
            Listing(company="B", title=title, url=url, location="New York, NY", description=TEXT)
            for title, url in (
                ("Analyst", "https://www.indeed.com/viewjob?jk=2"),
                ("Nurse", "https://simplify.jobs/p/3"),
                ("Clerk", "https://www.ziprecruiter.com/c/D/job/4"),
            )
        ),
    ]
    read(poller, sid)
    assert len(jobs(pg)) == 4
    public = [j for j in jobs(pg).values() if j["public"]]
    assert public and not any(publish.is_aggregator(j["url"]) for j in public)
