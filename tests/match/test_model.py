"""The language model's tokenizer, and the model itself where its files are."""

import builtins
import os
import types
from pathlib import Path

import numpy as np
import pytest

from appa.match import model as m

VOCAB = {w: i for i, w in enumerate(
    ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "v", "##ll", "##m", "cafe", "c", "+", "nurse", "你", "“", ".", "deploy", "##ing"])}  # fmt: skip


def pieces(text, most=32):
    """The pieces a text becomes, by name."""
    names = {i: w for w, i in VOCAB.items()}
    return [names[i] for i in m.Tokenizer(VOCAB)(text, most)]


def test_word_pieces():
    assert pieces("vLLM deploying") == ["[CLS]", "v", "##ll", "##m", "deploy", "##ing", "[SEP]"]
    assert pieces("Café “C++”.")[:6] == ["[CLS]", "cafe", "“", "c", "+", "+"]
    assert pieces("你nurse") == ["[CLS]", "你", "nurse", "[SEP]"]
    assert pieces("zzz") == ["[CLS]", "[UNK]", "[SEP]"]
    assert pieces("nurse\u200b\x00") == ["[CLS]", "nurse", "[SEP]"]


def test_long_text_is_cut_and_still_ends():
    assert pieces("nurse " * 100, 8) == ["[CLS]", *["nurse"] * 6, "[SEP]"]


def test_a_persons_words_are_not_remembered():
    read = m.Tokenizer(VOCAB)
    read("nurse", 8)
    assert read("Quillfeather nurse", 8, remember=False) == [2, 1, 10, 3]
    assert read._pieces.cache_info().currsize == 1


def test_the_model_reads_points_or_the_start_of_the_text():
    points = ["Do the first thing well " * 5, "Do the second thing well " * 5]
    assert m.reads("Nurse", points, "text") == "Nurse. " + " ".join(points)
    assert m.reads("Nurse", ["short"], "The  whole\ntext") == "Nurse. The whole text"


def test_without_its_files_there_is_no_model(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_DIR", str(tmp_path))
    assert m.load() is None


def test_the_runtime_never_reports_to_microsoft(monkeypatch):
    """Its reports are on by default. The switch works only if it is set before the first import, so one place imports it."""
    at_import = []
    fake = types.SimpleNamespace(disable_telemetry_events=lambda: at_import.append("off"))
    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    real_import = builtins.__import__

    def load(name, *rest, **kw):
        if name != "onnxruntime":
            return real_import(name, *rest, **kw)
        at_import.append(os.environ.get("ORT_DISABLE_TELEMETRY"))
        return fake

    monkeypatch.setattr(builtins, "__import__", load)
    assert m._runtime() is fake and at_import == ["1", "off"]
    monkeypatch.undo()
    root = Path(m.__file__).parents[1]
    assert [p.name for p in root.rglob("*.py") if "import onnxruntime" in p.read_text()] == ["model.py"]


def test_the_real_model_knows_what_goes_together():
    real = m.load()
    if real is None:
        pytest.skip("the model isn't here (appa model fetches it)")
    texts = ["LLM serving engineer. Optimize token latency on GPUs.", "Registered nurse. Care for ICU patients.",
             "Staff accountant. Month-end close and journal entries."]  # fmt: skip
    vecs = np.stack([np.frombuffer(v, np.int8) for v in real.jobs(texts)]).astype(np.float32)
    for ask, answer in (("inference engineering", 0), ("hospital nursing job", 1), ("bookkeeping", 2)):
        assert int((m.unit(vecs) @ real.ask(ask)).argmax()) == answer
