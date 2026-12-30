"""The rows résumés are matched with: written once per job, read by the model once per posting."""

import dataclasses

import numpy as np
from pollhelp import add_board, gh, read

from appa.match.model import DIM, JOB_TOKENS, TITLE_TOKENS
from appa.poller import matching, pointing

ABOUT = "Acme makes software for hospitals. " * 12


class Counting:
    """A model that counts what it was asked to read."""

    def __init__(self):
        self.read, self.titles = [], []

    def jobs(self, texts, most=JOB_TOKENS):
        kept = self.titles if most == TITLE_TOKENS else self.read
        kept += texts
        return [np.full(DIM, 1 + len(kept) % 100, np.int8).tobytes() for _ in texts]


def _rows(pg, role="poller"):
    """Every match row by job title and location."""
    q = "SELECT j.title, j.location, m.* FROM job_match m JOIN jobs j ON j.id = m.job_id"
    with pg.connect(role) as c:
        return {(r["title"], r["location"]): r for r in c.execute(q)}


def _load(poller, pg, board, listings, source=None):
    """Read a board of these listings and pick their points; returns the board's id."""
    board.jobs["acme"] = listings
    source = source or add_board(pg)
    read(poller, source)
    poller.pick_points()
    return source


def test_a_posting_is_read_once_for_all_its_cities(poller, pg, board, clock):
    text = ABOUT + "\nDuties\n- Fix bugs\n"
    _load(poller, pg, board, [
        gh(1, title="Analyst I", description=text, location="Boston, MA"),
        gh(2, title="Analyst I", description=text, location="Austin, TX"),
        gh(3, title="Nurse I", description=ABOUT + "Care for patients.", location="Austin, TX"),
    ])  # fmt: skip
    model = Counting()
    assert poller.match_jobs(model) == 3 + 3 + 3  # three rows, then three titles and three postings for the model
    rows = _rows(pg, "web")  # the website may read them
    assert len(rows) == 3 and len(model.read) == 2 and sorted(model.titles) == ["Analyst I", "Nurse I"]
    assert all(r["title_vec"] for r in rows.values())
    boston, austin = rows["Analyst I", "Boston, MA"], rows["Analyst I", "Austin, TX"]
    assert boston["vec"] == austin["vec"] and boston["kin"] == austin["kin"]
    assert rows["Nurse I", "Austin, TX"]["kin"] != austin["kin"]
    clock.advance(minutes=2)
    assert poller.match_jobs(model) == 0 and len(model.read) == 2  # nothing left to do


def test_a_new_city_takes_the_numbers_that_are_there(poller, pg, board, clock):
    text = ABOUT + "\nDuties\n- Fix bugs\n"
    source = _load(poller, pg, board, [gh(1, title="Analyst I", description=text, location="Boston, MA")])
    model = Counting()
    poller.match_jobs(model)
    clock.advance(hours=7)
    _load(poller, pg, board, [
        gh(1, title="Analyst I", description=text, location="Boston, MA"),
        gh(2, title="Analyst I", description=text, location="Austin, TX"),
    ], source)  # fmt: skip
    poller.match_jobs(model)
    assert len(model.read) == 1 and _rows(pg)["Analyst I", "Austin, TX"]["vec"] is not None


def test_a_changed_posting_is_written_and_read_again(poller, pg, board, clock):
    _load(poller, pg, board, [gh(1, title="Analyst I", description=ABOUT + "Use Excel.", location="Boston, MA")])
    model = Counting()
    poller.match_jobs(model)
    before = _rows(pg)["Analyst I", "Boston, MA"]
    with pg.connect() as c:
        c.execute("UPDATE job_text SET text = 'Now use Tableau and Python.', hash = 'new'")
        c.commit()
    clock.advance(minutes=2)
    poller.pick_points()
    poller.match_jobs(model)
    after = _rows(pg)["Analyst I", "Boston, MA"]
    assert after["terms"] != before["terms"] and after["changed_at"] > before["changed_at"]
    assert len(model.read) == 2 and after["vec"] != before["vec"]


def test_a_new_title_is_read_again_and_the_rest_of_the_titles_come_before_any_posting(poller, pg, board, clock):
    _load(poller, pg, board, [gh(i, title=f"Analyst I, Team {i}", location="Boston, MA", description=ABOUT + f"Task {i}.") for i in range(1, 4)])  # fmt: skip
    poller.settings = dataclasses.replace(poller.settings, title_batch=2, read_batch=5)
    model = Counting()
    poller.match_jobs(model)
    assert (len(model.titles), len(model.read)) == (2, 0)
    poller.match_jobs(model)
    assert (len(model.titles), len(model.read)) == (3, 3)
    with pg.connect() as c:
        c.execute("UPDATE jobs SET title = 'Nurse I' WHERE title = 'Analyst I, Team 2'")
        c.commit()
    clock.advance(minutes=2)
    poller.match_jobs(model)
    assert model.titles[3:] == ["Nurse I"] and _rows(pg)["Nurse I", "Boston, MA"]["title_vec"] is not None


def test_hidden_and_closed_jobs_get_no_row_and_no_model_means_no_numbers(poller, pg, board):
    _load(poller, pg, board, [gh(n, title=title, description=f"{ABOUT} {title}")
                              for n, title in enumerate(("Analyst I", "Nurse I", "Cook I"), 1)])  # fmt: skip
    with pg.connect() as c:
        c.execute("UPDATE jobs SET public = false WHERE title = 'Nurse I'")
        c.execute("UPDATE jobs SET closed_at = now() WHERE title = 'Cook I'")
        c.commit()
    assert poller.match_jobs(None) == 1
    assert [(k[0], r["vec"]) for k, r in _rows(pg).items()] == [("Analyst I", None)]


def test_a_backlog_is_worked_in_batches_newest_first(poller, pg, board):
    _load(poller, pg, board, [gh(i, title=f"Analyst I, Team {i}", location="Boston, MA", description=ABOUT + f"Task {i}.") for i in range(1, 6)])  # fmt: skip
    poller.settings = dataclasses.replace(poller.settings, match_batch=2, read_batch=1)
    model = Counting()
    done, read = [], []
    for _ in range(8):
        done.append(poller.match_jobs(model))
        read.append(len(model.read))
    assert done == [2, 2, 1 + 5 + 1, 1, 1, 1, 1, 0]  # the words of all five first, then their titles...
    assert read == [0, 0, 1, 2, 3, 4, 5, 5]  # ...then the slow part
    assert len(model.read) == 5


def test_a_deleted_job_takes_its_row_along(poller, pg, board):
    _load(poller, pg, board, [gh(1, title="Analyst I", location="Boston, MA")])
    poller.match_jobs(None)
    with pg.connect() as c:
        c.execute("DELETE FROM jobs")
        c.commit()
    assert _rows(pg) == {}


def test_a_closed_job_loses_its_row_and_gets_one_again_when_it_opens(poller, pg, board, clock):
    _load(poller, pg, board, [
        gh(n, title=title, description=f"{ABOUT} {title}") for n, title in enumerate(("Cashier", "Welder", "Cook"), 1)
    ])  # fmt: skip
    model = Counting()
    poller.match_jobs(model)
    assert len(_rows(pg)) == 3
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET closed_at = %s WHERE title = 'Cashier'", (clock(),))
        c.execute("UPDATE jobs SET public = false WHERE title = 'Welder'")
    clock.advance(hours=1)
    poller.match_jobs(model)
    assert [title for title, _ in _rows(pg)] == ["Cook"]
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET closed_at = NULL WHERE title = 'Cashier'")
    clock.advance(minutes=2)
    poller.match_jobs(model)
    rows = _rows(pg)
    assert len(rows) == 2 and all(r["vec"] for r in rows.values())


def test_a_job_deleted_or_being_saved_meanwhile_costs_only_its_own_row(poller, pg, board, clock, monkeypatch):
    _load(poller, pg, board, [
        gh(n, title=title, description=f"{ABOUT} {title}") for n, title in enumerate(("Cashier", "Welder", "Cook"), 1)
    ])  # fmt: skip
    job_row = matching.board.job_row
    with pg.connect() as saving, monkeypatch.context() as meanwhile:

        def slow_row(job_id, company, title, *rest):
            """Make the row while other threads delete one job and save another."""
            if title == "Cashier":
                with pg.connect() as c:
                    c.execute("DELETE FROM jobs WHERE id = %s", (job_id,))
            elif title == "Welder":
                saving.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
            return job_row(job_id, company, title, *rest)

        meanwhile.setattr(matching.board, "job_row", slow_row)
        poller.match_jobs(None)
        assert [title for title, _ in _rows(pg)] == ["Cook"]
    clock.advance(minutes=2)
    poller.match_jobs(None)
    assert {title for title, _ in _rows(pg)} == {"Cook", "Welder"}


def test_a_copy_that_is_being_deleted_is_not_waited_for(poller, pg, board, clock):
    """The read that deletes it may be waiting for this very batch: then neither would ever end."""
    text = ABOUT + "\nDuties\n- Fix bugs\n"
    source = _load(poller, pg, board, [gh(1, title="Analyst I", description=text, location="Boston, MA"),
                                       gh(2, title="Analyst I", description=text, location="Austin, TX")])  # fmt: skip
    poller.match_jobs(None)
    model = Counting()
    with pg.connect("poller") as c:
        c.execute("UPDATE job_match SET vec = %s WHERE job_id = (SELECT min(job_id) FROM job_match)", model.jobs(["x"]))
    clock.advance(hours=7)
    _load(poller, pg, board, [gh(n, title="Analyst I", description=text, location=place)
                              for n, place in enumerate(("Boston, MA", "Austin, TX", "Reno, NV"), 1)], source)  # fmt: skip
    with pg.connect() as deleting:
        deleting.execute("DELETE FROM job_match WHERE job_id = (SELECT max(job_id) FROM job_match)")
        with poller.pool.connection() as conn:
            conn.execute("SET LOCAL lock_timeout = '2s'")
            assert matching.fill(conn, 10) == 1
    assert _rows(pg)["Analyst I", "Reno, NV"]["vec"] is not None


def test_a_job_deleted_while_points_are_picked_costs_only_its_own(poller, pg, board, monkeypatch):
    board.jobs["acme"] = [gh(n, title=t, description=ABOUT + t) for n, t in enumerate(("Cook", "Welder"), 1)]
    read(poller, add_board(pg))
    points = pointing.points.points

    def slow(text):
        """Pick them while another thread deletes one of the jobs."""
        with pg.connect() as c:
            c.execute("DELETE FROM jobs WHERE title = 'Cook'")
        return points(text)

    monkeypatch.setattr(pointing.points, "points", slow)
    with poller.pool.connection() as conn:
        assert pointing.fill(conn, 10) == 2
        assert conn.execute("SELECT count(*) AS n FROM job_points").fetchone()["n"] == 1


def test_the_website_cannot_change_rows(pg):
    import psycopg
    import pytest

    with pg.connect("web") as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM job_match")


def test_a_row_is_due_only_once_its_points_are_picked(poller, pg, board):
    board.jobs["acme"] = [gh(1, title="Analyst I", description=ABOUT, location="Boston, MA")]
    read(poller, add_board(pg))
    with poller.pool.connection() as conn:
        assert matching.fill(conn, 10) == 0
    poller.pick_points()
    with poller.pool.connection() as conn:
        assert matching.fill(conn, 10) == 1
