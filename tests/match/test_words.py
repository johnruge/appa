"""Words are read the same way in a résumé and in a posting."""

import numpy as np

from appa.match import words


def test_word_endings_meet():
    for a, b in (("deploying", "deployed"), ("libraries", "library"), ("caches", "cache"), ("nurses", "nurse"),
                 ("planning", "planned"), ("optimizing", "optimized"), ("engineers", "engineer")):  # fmt: skip
        assert words.words(a) == words.words(b), (a, b)
    assert words.words("nursing") != words.words("nurse and nursery")[1:]


def test_names_of_tools_survive():
    got = words.words("C++, C#, .NET and Node.js; CI/CD pipelines, R&D")
    assert got[:4] == ["c++", "c#", ".net", "node.js"]
    assert {"ci/cd", "ci", "cd", "r&d"} <= set(got)


def test_it_and_the_operating_room_are_work():
    assert words.words("IT support, or help with it") == ["IT", "support", "help"]
    assert words.words("Registered Nurse - OR") == ["register", "nurs", "OR"]
    assert words.asked("Helped the ICU, OR and IT staff") == {"icu": 1, "OR": 1, "IT": 1, "staff": 1}


def test_words_come_with_how_they_were_written():
    assert dict(words.written("TensorRT and vLLM kernels")) == {
        "tensorrt": "TensorRT",
        "vllm": "vLLM",
        "kernel": "kernels",
    }


def test_words_every_resume_has_are_left_out():
    asked = words.asked("Motivated student. Teamwork, communication, CUDA, CUDA, soldering")
    assert asked == {"cuda": 2, "solder": 1}
    assert words.asked("Cut 4 of 1,900 calls by 9.5% in 24/7 G81 cycles") == words.asked("Cut calls G81 cycles")


def test_pack_says_which_words_the_title_has():
    terms, counts = words.pack("Nurse Intern", ["Assist nurses"], "Our nurses care. " * 200)
    n = dict(zip(words.unpack(terms).tolist(), counts, strict=True))
    nurse, care = words.hashed([words.stem("nurse"), "care"]).tolist()
    assert n[nurse] & words.IN_TITLE and not n[care] & words.IN_TITLE
    assert n[nurse] & words.MOST == words.MOST  # cut at the most a count can hold
    assert (np.diff(words.unpack(terms).astype(np.int64)) > 0).all()


def test_a_job_without_words_packs_to_nothing():
    assert words.pack("", [], "") == (b"", b"")


def test_kin_ignores_case_and_punctuation_but_not_the_company():
    assert words.kin("Acme, Inc.", "Staff Nurse - ICU") == words.kin("ACME INC", "staff nurse (icu)")
    assert words.kin("Acme", "Staff Nurse") != words.kin("Other", "Staff Nurse")
    assert -(2**63) <= words.kin("Acme", "Staff Nurse") < 2**63
