"""Scoring every job for one person."""

import tracemalloc
import zlib
from dataclasses import replace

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
        out.append(replace(row, vec=model.jobs([reads])[0], title_vec=model.jobs([title])[0]) if model else row)
    return out


def built(**kw):
    """A board holding JOBS."""
    out = b.Board()
    out.put(rows(**kw))
    return out


def best(board, resume="", want="", allowed=tuple(JOBS), model=None):
    """The matched jobs."""
    return board.match(b.ask(resume, want, model), np.array(allowed))


def test_a_resume_finds_its_niche():
    assert best(built(), "Wrote CUDA kernels. Served models with vLLM and TensorRT.")[0].job_id == 1


# What a program of these names reads like, and an engineer who only mentions the tool those other jobs live by.
STAFF = {
    "Software Engineer": "Ship features in TypeScript and Python behind an API. Review code, fix bugs.",
    "Product Engineer": "Build product features end to end in TypeScript, talk to users, review code.",
    "Revenue Operations Analyst": "Own HubSpot. HubSpot reports, HubSpot workflows, pipeline and quota dashboards.",
    "Marketing Coordinator": "Send campaigns in HubSpot, plan events, write posts.",
    "Line Cook": "Prep, grill and clean.",
}
ENGINEER = "Built features in TypeScript and Python. Fixed bugs, reviewed code. Synced contacts with the HubSpot API."


def staffed(model=None, many=8):
    """A board with `many` companies that each have every job in STAFF."""
    kinds = list(STAFF.items())
    jobs = {n * 10 + k: (f"Firm {n}", *kind) for n in range(1, many + 1) for k, kind in enumerate(kinds)}
    out = b.Board()
    out.put(rows(jobs, model))
    return out, {i: title for i, (_, title, _) in jobs.items()}


@pytest.mark.parametrize("model", [None, FakeModel()])
def test_a_tool_on_the_side_does_not_pull_in_other_kinds_of_work(model):
    board, titles = staffed(model)
    got = [titles[f.job_id] for f in best(board, ENGINEER, allowed=tuple(titles), model=model)]
    assert set(got[:16]) == {"Software Engineer", "Product Engineer"}


def test_what_the_best_matches_are_called_brings_up_more_of_them():
    """A title says what the job is, also where the text says little."""
    jobs = {n: (f"Firm {n}", "Forward Deployed Engineer", "Work with customers, write Python.") for n in range(1, 12)}
    jobs |= {n: (f"Firm {n}", "Operations Associate", "Work with customers, write memos.") for n in range(20, 32)}
    jobs |= {40: ("Quiet", "Forward Deployed Engineer", "Join us."), 41: ("Quiet", "Operations Associate", "Join us.")}
    board = b.Board()
    board.put(rows(jobs))
    score = {f.job_id: f.score for f in best(board, "Python for customers.", allowed=tuple(jobs))}
    assert score[40] > 0.3 and 41 not in score


def test_a_job_scores_the_same_whatever_else_is_shown():
    board, titles = staffed(FakeModel())
    every = {f.job_id: f.score for f in best(board, ENGINEER, allowed=tuple(titles), model=FakeModel())}
    few = best(board, ENGINEER, allowed=(12, 13, 14), model=FakeModel())
    assert few and all(f.score == every[f.job_id] for f in few)


def test_the_level_decides_between_jobs_that_fit_alike():
    board, titles = staffed()
    ids = np.array(sorted(titles))
    suits = np.where(ids == 50, 0.05, 0.0)
    got = board.match(b.ask(ENGINEER, "", None), ids, suits)
    plain = board.match(b.ask(ENGINEER, "", None), ids)
    assert got[0].job_id == 50 and plain[0].job_id != 50
    assert board.match(b.ask("zymurgy", "", None), ids, suits) == []  # it adds to a fit, and isn't one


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
    want = [(f.job_id, f.score) for f in best(once, resume, allowed=tuple(jobs))]
    assert want and [(f.job_id, f.score) for f in best(often, resume, allowed=tuple(jobs))] == want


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
    assert best(board, "", "C++or Java, sales") != []


def test_a_wish_in_a_sentence_leaves_out_what_someone_does_not_want():
    jobs = {
        1: ("A", "Machine Learning Engineer", "Train models."),
        2: ("B", "Sales Representative - Remote", "Sell plans. Remote is fine."),
        3: ("C", "Chicago Store Clerk", "Small company, big heart."),
        4: ("D", "Sales Engineer, Machine Learning", "Sell models."),
    }
    board = b.Board()
    board.put(rows(jobs))
    wish = "machine learning engineer at a small company in Chicago, remote is fine, no sales"
    assert [f.job_id for f in best(board, "", wish, allowed=tuple(jobs))] == [1]
    found = [f.job_id for f in best(board, "Trained models to sell plans. Remote.", wish, allowed=tuple(jobs))]
    assert found[0] == 1 and not {2, 4} & set(found)
    found = [f.job_id for f in best(board, "Trained models to sell plans.", "no sales", allowed=tuple(jobs))]
    assert found == [1]  # a wish that only says what not leaves the rest to the résumé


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
