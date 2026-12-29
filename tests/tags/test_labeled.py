"""The tagger against the hand-labeled postings (tests/tags/fixtures/labeled.jsonl).

A wrong tag is worse than a missing one, so the floors are on precision; recall floors only catch a
rule that stopped firing. Print the full table with:  .venv/bin/python tests/tags/tagscore.py -v
"""

from __future__ import annotations

import pytest
import tagscore

# Tags set on fewer rows than this are too few to hold to a floor.
MIN_SET = 5
PRECISION_FLOOR = {"dev": 0.95, "test": 0.88}
RECALL_FLOOR = {
    "level": 0.85, "years_min": 0.8, "workplace": 0.6, "country": 0.9, "region": 0.85, "job_type": 0.9,
    "family": 0.7, "salary_min": 0.75,
}  # fmt: skip


@pytest.fixture(scope="module", params=["dev", "test"])
def scored(request):
    """The score of every tag on one split."""
    return request.param, tagscore.score(request.param)


def test_fixture_has_both_splits():
    """The labeled set is there and split into dev and test."""
    assert len(tagscore.rows("dev")) >= 250
    assert len(tagscore.rows("test")) >= 200


def test_precision_floor(scored):
    """Every tag the rules set is right often enough."""
    split, scores = scored
    low = {
        t: f"{s.right}/{s.set}" for t, s in scores.items() if s.set >= MIN_SET and s.precision < PRECISION_FLOOR[split]
    }
    assert not low, f"{split}: precision below {PRECISION_FLOOR[split]}: {low}"


def test_recall_floor(scored):
    """The main rules still find what they used to."""
    split, scores = scored
    low = {t: f"{scores[t].right}/{scores[t].labeled}" for t, f in RECALL_FLOOR.items() if scores[t].recall < f}
    assert not low, f"{split}: recall below floor: {low}"


def test_every_set_tag_has_evidence():
    """Each non-default value comes with the rule that set it and a short quote."""
    from appa.tags import tag

    for row in tagscore.rows("dev")[:120]:
        t = tag(tagscore.posting(row))
        for name, default in tagscore.DEFAULTS.items():
            if name in ("years_min", "salary_max"):
                continue
            if getattr(t, name) != default:
                ev = [e for e in t.evidence if e.tag == name]
                assert ev, f"{row['id']}: {name} has no evidence"
                assert ev[0].rule and len(ev[0].snippet.split()) <= 25
