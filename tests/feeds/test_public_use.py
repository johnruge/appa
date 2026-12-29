"""Every source says whether its jobs may be shown on the public board, and why."""

from __future__ import annotations

import pytest

from appa.feeds import LOAD_ERRORS, PUBLIC_USE, boards_registry, lists_registry

# Boards that are really aggregators (many companies through one paid API), not an employer's own board.
AGGREGATOR_BOARDS = {"jsearch"}
EMPLOYER_ATS = {"greenhouse", "lever", "lever_eu", "ashby", "workday", "oracle_hcm", "icims", "eightfold", "phenom"}
EMPLOYER_ATS |= {"workable", "recruitee", "teamtailor", "personio", "bamboohr", "jazzhr", "rippling", "taleo"}


def _all():
    """(kind, name, feed) for every registered source."""
    return [("list", n, f) for n, f in lists_registry().items()] + [
        ("board", n, f) for n, f in boards_registry().items()
    ]


def test_every_module_loads():
    assert LOAD_ERRORS == {}


@pytest.mark.parametrize("kind,name,feed", _all(), ids=lambda x: x if isinstance(x, str) else "")
def test_valid_public_use_with_reason(kind, name, feed):
    assert feed.public_use in PUBLIC_USE
    assert feed.terms.startswith(f"Public use: {feed.public_use}, "), "the terms string must say why"


def test_no_aggregator_is_allowed():
    assert [n for n, f in lists_registry().items() if f.public_use == "allowed"] == []
    assert [
        n for n in AGGREGATOR_BOARDS if n in boards_registry() and boards_registry()[n].public_use == "allowed"
    ] == []


def test_employer_boards_are_allowed():
    boards = boards_registry()
    assert {n for n in EMPLOYER_ATS if boards[n].public_use != "allowed"} == set()


@pytest.mark.parametrize(
    "name,expected",
    [
        ("usajobs", "attribution"),
        ("simplify_newgrad", "discovery_only"),
        ("jobright_swe_newgrad", "discovery_only"),
        ("hn_whoishiring", "discovery_only"),
        ("hn_jobstories", "discovery_only"),
    ],
)
def test_known_lists(name, expected):
    assert lists_registry()[name].public_use == expected


def test_no_forbidden_source_is_registered():
    # A source whose terms or robots.txt forbid a public service is not read at all, so it has no adapter here.
    assert [n for _, n, f in _all() if f.public_use == "forbidden"] == []
