"""Score appa.tags against the hand-labeled postings: precision and recall per tag, per split.

Run it to print a table:  .venv/bin/python tests/tags/tagscore.py [dev|test|all]

Precision counts only the values the tagger set (non-default): of those, how many match the label.
Recall: of the labeled non-default values, how many the tagger got right. A wrong tag is worse than a
missing one, so precision is the number to watch.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "labeled.jsonl"

# Each tag and its "nothing said" value.
DEFAULTS = {
    "level": "unconfirmed",
    "years_min": None,
    "sponsorship": "unknown",
    "citizenship": "not_mentioned",
    "clearance": "not_mentioned",
    "workplace": "unknown",
    "country": None,
    "region": None,
    "job_type": "unknown",
    "family": "other",
    "salary_min": None,
    "salary_max": None,
    "deadline": None,
    "start_date": None,
    "start_immediately": False,
}


@dataclass
class Score:
    """Counts for one tag."""

    set: int = 0  # the tagger set a non-default value
    right: int = 0  # ...and it matched the label
    labeled: int = 0  # the label is non-default
    misses: list = field(default_factory=list)  # (id, got, want) where got is default but want isn't
    wrong: list = field(default_factory=list)  # (id, got, want) where got is non-default and differs

    @property
    def precision(self) -> float:
        """Share of set values that were right (1.0 when nothing was set)."""
        return self.right / self.set if self.set else 1.0

    @property
    def recall(self) -> float:
        """Share of labeled values that the tagger found."""
        return self.right / self.labeled if self.labeled else 1.0


def rows(split: str = "all") -> list[dict]:
    """The labeled rows, optionally only one split ('dev' or 'test')."""
    out = [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]
    return [r for r in out if split == "all" or r["split"] == split]


def posting(row: dict):
    """The appa.tags.Posting for a labeled row."""
    from appa.tags import Posting

    p = row["posting"]
    return Posting(
        title=p["title"],
        company=p.get("company", ""),
        location=p.get("location", ""),
        text=p.get("text", ""),
        hints=p.get("hints", {}),
    )


def _norm(tag: str, v):
    """A value in a comparable form (dates as ISO text, start dates lower-cased)."""
    if v is None:
        return None
    if tag == "deadline":
        return str(v)[:10]
    if tag == "start_date":
        return " ".join(str(v).lower().split())
    return v


def _same(tag: str, got, want) -> bool:
    """Whether a tagger value matches the label (salaries within 1%, start dates by containment)."""
    if tag in ("salary_min", "salary_max") and got is not None and want is not None:
        return abs(got - want) <= 0.01 * max(want, 1)
    if tag == "start_date" and got and want:
        return got in want or want in got  # free text: "summer 2027" matches "summer 2027 (may-aug)"
    return got == want


def score(split: str = "all") -> dict[str, Score]:
    """Run the tagger over every labeled row and count right, wrong and missed values per tag."""
    from appa.tags import tag

    out = {t: Score() for t in DEFAULTS}
    for row in rows(split):
        got_tags = tag(posting(row))
        for t, default in DEFAULTS.items():
            got = _norm(t, getattr(got_tags, t))
            want = _norm(t, row["labels"].get(t))
            s = out[t]
            if want != default:
                s.labeled += 1
            if got != default:
                s.set += 1
                if _same(t, got, want):
                    s.right += 1
                else:
                    s.wrong.append((row["id"], got, want))
            elif want != default:
                s.misses.append((row["id"], got, want))
    return out


def table(split: str) -> str:
    """The score table for one split as text."""
    lines = [
        f"split={split} rows={len(rows(split))}",
        f"{'tag':18} {'set':>4} {'right':>5} {'P':>6} {'lab':>4} {'R':>6}",
    ]
    for t, s in score(split).items():
        lines.append(f"{t:18} {s.set:4} {s.right:5} {s.precision:6.3f} {s.labeled:4} {s.recall:6.3f}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    args = sys.argv[1:] or ["dev", "test"]
    show = "-v" in args
    for sp in [a for a in args if a != "-v"]:
        print(table(sp))
        if show:
            for t, s in score(sp).items():
                for i, g, w in s.wrong:
                    print(f"  WRONG {t} {i}: got {g!r} want {w!r}")
                for i, _, w in s.misses:
                    print(f"  MISS  {t} {i}: want {w!r}")
        print()
