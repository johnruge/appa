"""Scoring every job for one person."""

import tracemalloc
import zlib

import numpy as np
import pytest

from appa.match import board as b
from appa.match.model import DIM, unit

JOBS = {  # id: (company, title, text)
    1: (
        "Baseten",
        "Software Engineer, Inference",
        "Make LLM serving fast. CUDA kernels, vLLM, TensorRT, quantization.",
    ),
    2: ("Acme", "Software Engineer", "Build web pages in React and TypeScript with a friendly team."),
    3: ("Mercy", "Registered Nurse, ICU", "Care for critical patients. RN licence, telemetry, medication."),
    4: ("Ledger", "Staff Accountant", "Month-end close, journal entries, reconciliations in NetSuite."),
    5: ("Ledger", "Staff Accountant", "Month-end close, journal entries, reconciliations in NetSuite."),
    6: ("Shop", "Store Associate", "Greet customers, stock shelves, run the register."),
}


class FakeModel:
    """Stands in for the language model: texts that share words get close numbers."""

    def ask(self, text):
        v = np.zeros(DIM, np.float32)
        for w in b.words.words(text):
            v[zlib.crc32(w.encode()) % DIM] += 1
        return unit(v)

    def jobs(self, texts):
        return [np.round(self.ask(t) * 127).astype(np.int8).tobytes() for t in texts]


def rows(jobs=JOBS, model=None):
    """The jobs' rows, with the fake model's numbers if asked."""
    out = []
    for i, (company, title, text) in jobs.items():
        row, reads = b.job_row(i, company, title, [], text)
        out.append(b.Row(row.job_id, row.kin, row.terms, row.counts, model.jobs([reads])[0] if model else None))
    return out


def built(**kw):
    """A board holding JOBS."""
    out = b.Board()
    out.put(rows(**kw))
    return out


def best(board, resume="", want="", allowed=tuple(JOBS), model=None):
    """The matched jobs."""
    return board.match(b.ask(resume, want, model), np.array(allowed))


def test_a_resume_finds_its_niche_and_says_why():
    first = best(built(), "Wrote CUDA kernels. Served models with vLLM and TensorRT.")[0]
    assert first.job_id == 1
    assert len(first.why) == b.WHY and set(first.why) <= {"CUDA", "kernels", "vLLM", "TensorRT", "Served"}


def test_filler_words_are_never_given_as_the_reason():
    jobs = rows(
        {
            1: ("Acme", "Rigger", "You ran the crane and wrote reports."),
            2: ("Acme", "Baker", "Bread."),
            3: ("Acme", "Usher", "Doors."),
        }
    )
    board = b.Board()
    board.put(jobs)
    [fit] = best(board, "Ran a crane. Wrote things.", allowed=(1, 2, 3))
    assert fit.why == ("crane",)


def test_only_allowed_jobs_come_back():
    assert [f.job_id for f in best(built(), "CUDA vLLM React", allowed=(2, 3))] == [2]
    assert best(built(), "CUDA", allowed=()) == []


def test_copies_of_a_posting_are_shown_once_with_the_newest_first():
    got = best(built(), "journal entries reconciliations")
    assert [(f.job_id, f.copies) for f in got] == [(5, 1)]
    assert best(built(), "journal entries reconciliations", allowed=(4,))[0].copies == 0


def test_what_someone_wants_counts_by_the_title():
    resume = "Cashier: greeted customers, ran the register, stocked shelves."
    assert best(built(), resume)[0].job_id == 6
    assert {f.job_id for f in best(built(), resume, "registered nurse")[:2]} == {3, 6}
    assert best(built(), "", "accountant")[0].job_id == 5
    ranked = [f.job_id for f in best(built(), "React. Journal entries.", "staff accountant")]
    assert ranked[0] == 5


def test_the_model_finds_jobs_that_share_no_rare_word():
    model = FakeModel()
    with_model = best(built(model=model), "", "inference software", model=model)
    assert with_model[0].job_id == 1


def test_a_job_the_model_has_not_read_is_scored_by_its_words():
    model = FakeModel()
    board = built(model=model)
    board.put([r for r in rows() if r.job_id == 1])  # back to having no numbers
    got = best(board, "CUDA kernels vLLM TensorRT quantization", model=model)
    assert got[0].job_id == 1 and got[0].score == 1.0


def test_no_shared_word_means_no_match():
    assert best(built(), "zymurgy") == []


def test_put_replaces_and_drop_forgets():
    board = built()
    board.put(rows({1: ("Baseten", "Office Manager", "Order snacks.")}))
    assert len(board) == 6 and best(board, "CUDA vLLM") == []
    board.drop([1, 99])
    assert board.ids() == {2, 3, 4, 5, 6}


@pytest.mark.parametrize("step", [1, 7])
def test_many_small_updates_give_the_same_answer_as_one_load(step):
    rng = np.random.default_rng(0)
    vocab = [f"skill{i}" for i in range(300)]
    jobs = {i: (f"C{i}", f"Role {vocab[i % 300]}", " ".join(rng.choice(vocab, 30))) for i in range(1, 120)}
    all_rows = rows(jobs)
    once, often = b.Board(), b.Board()
    once.put(all_rows)
    for at in range(0, len(all_rows), step):
        often.put(all_rows[at : at + step])
    often.put(all_rows[:40])  # and again
    assert len(often._blocks) < 10 and often.ids() == once.ids()
    resume = "skill3 skill17 skill200 skill44"
    want = [(f.job_id, f.score, f.why) for f in best(once, resume, allowed=tuple(jobs))]
    assert want and [(f.job_id, f.score, f.why) for f in best(often, resume, allowed=tuple(jobs))] == want


def test_wants_are_split():
    assert b.wants("ML engineer, data analyst or CI/CD engineer; ,") == [
        "ML engineer",
        "data analyst",
        "CI/CD engineer",
    ]
    assert len(b.wants(", ".join(f"job{i}" for i in range(20)))) == b.MOST_WANTS
    assert b.wants("the, and") == []
    assert b.wants("OR nurse, ICU or OR nurse") == ["OR nurse", "ICU", "OR nurse"]  # an operating room nurse
    assert best(built(), "", "C++or Java, React") != []


def test_what_someone_wants_is_read_as_they_mean_it():
    jobs = {
        1: ("A", "IT Support Technician", "Fix laptops."),
        2: ("B", "Support Coordinator", "Help students. It is fun, or so they say."),
        3: ("C", "Registered Nurse - OR", "Assist surgeons."),
        4: ("D", "Registered Nurse", "Care for patients in it or near it."),
        5: ("E", "Entry Level Sales - Remote", "Sell insurance."),
        8: ("H", "New Graduate Accountant", "Close the books."),
        9: ("I", "Accountant", "Close the books."),
        6: ("F", "Help Desk Analyst", "Answer tickets."),
        7: ("G", "Front Desk Associate", "Greet guests."),
        10: ("J", "Data Entry Clerk", "Type orders."),
        11: ("K", "Entry Level Data Center Technician", "Rack servers."),
        12: ("L", "Finance Analyst", "Build budgets."),
    }
    board = b.Board()
    board.put(rows(jobs))
    for want, first in (("it support", 1), ("IT", 1), ("or nurse", 3), ("OR nurse", 3), ("entry level nurse", 4), ("entry-level nurse", 4),
                        ("jr. nurse", 4), ("new grad nurse", 4), ("help desk", 6), ("entry level", 5),
                        ("new grad accountant", 8), ("accountant", 9), ("data entry", 10), ("entry level data entry clerk", 10),
                        ("entry-level data", 11), ("finance, I enjoy it", 12), ("finance but it has to be fun", 12)):  # fmt: skip
        assert best(board, "", want, allowed=tuple(jobs))[0].job_id == first, want
    assert b.wants("finance, I enjoy it") == ["finance", "I enjoy it"]


def test_a_long_resume_of_common_words_needs_little_memory(monkeypatch):
    monkeypatch.setattr(b, "BLOCK", 50)
    vocab = [f"skill{i}" for i in range(1500)]
    rng = np.random.default_rng(0)
    board = b.Board()
    board.put(rows({i: (f"C{i}", "Role", " ".join(rng.choice(vocab, 200))) for i in range(1, 400)}))
    places = sum(len(block.terms) for block in board._blocks)
    asked = b.ask(" ".join(vocab), "", None)
    tracemalloc.start()
    got = board.match(asked, np.arange(1, 400))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert got and peak < 20 * places  # noting down every place of every word takes over 60 bytes for each


def test_a_job_with_no_words_does_no_harm():
    board = b.Board()
    board.put([b.Row(1, 1, b"", b"", None), *rows({2: JOBS[2]}), b.Row(3, 3, b"", b"", None)])
    assert [f.job_id for f in best(board, "React", allowed=(1, 2, 3))] == [2]
