"""docs/JOB-SOURCES.md lists exactly what the registry has, with each source's public_use and why."""

from __future__ import annotations

from appa.feeds import boards_registry, catalog, lists_registry


def test_every_source_has_a_reason():
    feeds = list(lists_registry().values()) + list(boards_registry().values())
    assert [f for f in feeds if not catalog.reason(f)] == []


def test_doc_matches_registry():
    text = catalog.DOC.read_text(encoding="utf-8")
    assert catalog.markdown() in text, "run: python -m appa.feeds.catalog"


def test_update_rewrites_only_the_generated_part(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(f"intro\n\n{catalog.START}\nSTALE-PLACEHOLDER\n{catalog.END}\n\noutro\n", encoding="utf-8")
    assert catalog.update(doc) is True
    text = doc.read_text(encoding="utf-8")
    assert (
        text.startswith("intro\n\n") and text.endswith(f"{catalog.END}\n\noutro\n") and "STALE-PLACEHOLDER" not in text
    )
    assert catalog.update(doc) is False
