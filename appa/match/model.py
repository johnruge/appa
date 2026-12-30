"""The small language model that turns a text into 256 numbers, so that texts about the same work are close.

mdbr-leaf-ir by MongoDB (Apache-2.0): 23 million parameters, 23 MB, run here by onnxruntime on one processor core.
Nothing is sent anywhere. The image has the files (Dockerfile); on your own machine `appa model` fetches them.
Its tokenizer is BERT's, written out below: the usual package brings a download client this server has no use for.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np

NAME = "mdbr-leaf-ir"
REVISION = "4262131b32c3182bd06e67e92ae69d7bd66e0c5c"
# What a folder must hold, with each file's SHA-256: anything else is refused.
FILES = {
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",  # gitleaks:allow
    "model_quantized.onnx": "8c08cb4ecc00bad721b117a85738c537ceb9b85b3eedc52d9c6906fddaa55718",
    "model_quantized.onnx_data": "e77ea96a124230e23e5bac8e26c3ffe5410154973d8635673fa0220b06c13f8b",
}
DIM = 256  # the model gives 768 numbers and was trained so that the first 256 do nearly as well
JOB_TOKENS, ASK_TOKENS, TITLE_TOKENS = 256, 256, 64
ASK = "Represent this sentence for searching relevant passages: "  # what the model expects before a question
BATCH = 8
FOLDER = Path(__file__).resolve().parents[2] / "data" / "model"

_SPLIT = re.compile(r"[!-/:-@\[-`{-~]|[^\s!-/:-@\[-`{-~]+")  # one punctuation mark, or a run of anything else
_CJK = re.compile("([\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f])")


def _clean(text: str) -> str:
    """Text as BERT reads it: no control characters, lower case, no accents, Chinese characters apart."""
    if not text.isascii():
        text = "".join(
            " " if c.isspace() else c
            for c in text
            if c.isspace() or (c != "\ufffd" and not unicodedata.category(c).startswith("C"))
        )
        text = _CJK.sub(r" \1 ", text)
        text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    else:
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return text.lower()


def _runs(text: str) -> list[str]:
    """The words and punctuation marks of a cleaned text."""
    out = []
    for run in _SPLIT.findall(text):
        if run.isascii():
            out.append(run)
            continue
        word = ""
        for c in run:  # punctuation from outside ASCII also stands alone
            if unicodedata.category(c).startswith("P"):
                out += [word, c] if word else [c]
                word = ""
            else:
                word += c
        if word:
            out.append(word)
    return out


class Tokenizer:
    """BERT's word pieces: each word becomes the longest pieces the vocabulary has ("vllm" -> "v", "##ll", "##m")."""

    def __init__(self, vocab: dict[str, int]):
        """vocab: every piece and its number."""
        self._vocab = vocab
        self._start, self._end, self._unknown = vocab["[CLS]"], vocab["[SEP]"], vocab["[UNK]"]
        self._pieces = lru_cache(maxsize=20_000)(self._cut)

    def _cut(self, word: str) -> tuple[int, ...]:
        """One word's pieces; the unknown mark when some part of it isn't in the vocabulary."""
        if len(word) > 100:
            return (self._unknown,)
        out, at = [], 0
        while at < len(word):
            for end in range(len(word), at, -1):
                piece = self._vocab.get(("##" if at else "") + word[at:end])
                if piece is not None:
                    break
            else:
                return (self._unknown,)
            out.append(piece)
            at = end
        return tuple(out)

    def __call__(self, text: str, most: int, remember: bool = True) -> list[int]:
        """The numbers of a text's pieces, cut to `most` with the start and end marks. Words are remembered to save
        time, but not a person's."""
        pieces = self._pieces if remember else self._cut
        out = [self._start]
        for word in _runs(_clean(text)):
            out += pieces(word)
            if len(out) >= most:
                break
        return [*out[: most - 1], self._end]


def _runtime():
    """onnxruntime, with its reports to Microsoft switched off: they are on by default, and must be off before it loads.
    Imported here, so that commands that don't match anything start without it."""
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    import onnxruntime

    onnxruntime.disable_telemetry_events()
    return onnxruntime


class Model:
    """The model, loaded. Safe to use from several threads; runs one batch at a time on one core."""

    def __init__(self, folder: Path):
        """Load the files in `folder`."""
        onnxruntime = _runtime()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = options.enable_mem_pattern = False  # give memory back between runs
        options.log_severity_level = 3
        self._session = onnxruntime.InferenceSession(
            str(folder / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._tokens = Tokenizer(json.loads((folder / "tokenizer.json").read_text())["model"]["vocab"])
        self._lock = threading.Lock()

    def _run(self, texts: list[str], most: int, remember: bool = True) -> np.ndarray:
        """One batch: each text's first DIM numbers, scaled to length 1."""
        ids = [self._tokens(t, most, remember) for t in texts]
        width = max(map(len, ids))
        table = np.array([i + [0] * (width - len(i)) for i in ids], dtype=np.int64)
        feed = {"input_ids": table, "attention_mask": (table != 0).astype(np.int64), "token_type_ids": table * 0}
        with self._lock:
            out = self._session.run(["sentence_embedding"], {k: v for k, v in feed.items() if k in self._inputs})[0]
        return unit(out[:, :DIM].astype(np.float32))

    def jobs(self, texts: list[str], most: int = JOB_TOKENS) -> list[bytes]:
        """The numbers of each text about a job (a posting, or a title) as DIM signed bytes, for storing."""
        out: list[bytes] = [b""] * len(texts)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # texts of a length together: less padding
        for at in range(0, len(order), BATCH):
            batch = order[at : at + BATCH]
            v = self._run([texts[i] for i in batch], most)
            whole = np.round(v * 127 / np.abs(v).max(axis=1, keepdims=True)).astype(np.int8)
            for i, row in zip(batch, whole, strict=True):
                out[i] = row.tobytes()
        return out

    def ask(self, text: str) -> np.ndarray:
        """The numbers of a résumé, or of what someone wants, to compare with the jobs'."""
        return self._run([ASK + text], ASK_TOKENS, remember=False)[0]


def unit(v: np.ndarray) -> np.ndarray:
    """Each row scaled to length 1."""
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def reads(title: str, points: list[str], body: str) -> str:
    """What the model reads of a job: its title and main points, or the start of the text when those say little."""
    told = " ".join(points)
    return f"{title}. {told if len(told) > 200 else ' '.join(body[:4000].split())[:1400]}"[:1800]


def fetch() -> Path:
    """Download the files into folder(), checking each against its SHA-256; the ones already there are kept."""
    import httpx

    here = folder()
    here.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        if (here / name).is_file() and hashlib.sha256((here / name).read_bytes()).hexdigest() == digest:
            continue
        path = name if name.endswith(".json") else f"onnx/{name}"
        url = f"https://huggingface.co/MongoDB/{NAME}/resolve/{REVISION}/{path}"
        got = httpx.get(url, follow_redirects=True, timeout=120).raise_for_status().content
        if hashlib.sha256(got).hexdigest() != digest:
            raise ValueError(f"{name} isn't the file it should be")
        (here / name).write_bytes(got)
    return here


def folder() -> Path:
    """Where the model's files are: MODEL_DIR, or data/model."""
    return Path(os.environ.get("MODEL_DIR", "").strip() or FOLDER)


def load() -> Model | None:
    """The model, or None when its files aren't there (matching then uses words and titles alone)."""
    here = folder()
    return Model(here) if all((here / name).is_file() for name in FILES) else None
