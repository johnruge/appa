"""Words as the matcher counts them: the same on both sides, so a résumé's "deployed" meets a posting's "deploying".

A job's words are stored as numbers (a hash of each word) with how often each is used, so the website can compare
postings without being able to read them.
"""

from __future__ import annotations

import hashlib
import re
import sys
import zlib
from collections import Counter
from collections.abc import Iterable

import numpy as np

# Bump when words are read or packed differently; the poller then writes every job's row again.
VERSION = 1
MAX_BODY = 12_000  # characters of a posting that are read
TITLE, POINTS = 4, 2  # how much a word counts in the title and in the main points, beside once in the text
IN_TITLE = 0x80  # set on a word's count when the title has it
MOST = 0x7F

_TOKEN = re.compile(r"[a-zA-Z0-9.][a-zA-Z0-9+#./&-]*")  # keeps c++, c#, ci/cd, .net, node.js, r&d
_COMMON = frozenset(
    "a an the and or of to in for on with at by from as is are be been was were will would can could may might shall "
    "should must this that these those it its we our us you your they their them he she his her i my me who whom which "
    "what when where why how all any each every both more most other some such no nor not only own same so than too "
    "very s t don now about above after again against before below between during further here there into out over "
    "under up down off through while if then else also able etc per via within across among including include includes "
    "using use used new day days week weeks month months year years time full part job jobs role position work working "
    "works team teams company experience skills ability strong good great well make made".split()
)
# Two of those are also work, when they are in capitals: "IT support", "OR nurse". They count as words of their own.
_CAPITALS = frozenset({"IT", "OR"})
# Words nearly every résumé has. They say nothing about the job someone wants.
_RESUME = frozenset(
    "communication teamwork leadership organized detail oriented motivated passionate problem solving fast paced "
    "environment excellent responsible interpersonal multitask member members gpa dean list club president university "
    "college school student students graduated expected coursework relevant education interests hobbies references "
    "email phone linkedin github com example help".split()
)


def stem(word: str) -> str:
    """A word without its plural, -ing, -ed or final -e: "libraries" -> "library", "deploying" -> "deploy". Only the
    safe endings: a wrong cut would join two different words."""
    if len(word) < 5 or not word.isalpha():
        return word
    if word.endswith("ies"):
        word = word[:-3] + "y"
    elif word.endswith(("sses", "shes", "ches", "xes")):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for ending in ("ing", "ed"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            word = word[: -len(ending)]
            if word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    return word[:-1] if word.endswith("e") and len(word) > 4 else word


def written(text: str) -> list[tuple[str, str]]:
    """Every word of a text worth counting, as (its stem, the word as written). "CI/CD" counts as itself and as "CI"
    and "CD"."""
    out = []
    for raw in _TOKEN.findall(text):
        word = raw if raw.lower() == ".net" else raw.strip("./-&")
        parts = [word, *(p for p in re.split(r"[/-]", word) if len(p) > 1)] if "/" in word or "-" in word else [word]
        for p in parts:
            if p in _CAPITALS:
                out.append((p, p))
            elif p and p.lower() not in _COMMON:
                out.append((stem(p.lower()), p))
    return out


def words(text: str) -> list[str]:
    """The stems of a text's words, in order."""
    return [s for s, _ in written(text)]


def hashed(terms: Iterable[str]) -> np.ndarray:
    """Each word as a 32-bit number (two of 100,000 words share one about once)."""
    return np.array([zlib.crc32(t.encode()) for t in terms], dtype=np.uint32)


def pack(title: str, points: Iterable[str], body: str) -> tuple[bytes, bytes]:
    """A job's words for storing: their hashes (4 bytes each, little-endian, ascending) and how much each counts
    (1 byte each, with IN_TITLE set on the title's words)."""
    top = words(title)
    count: Counter[str] = Counter()
    for terms, weight in ((top, TITLE), (words(" ".join(points)), POINTS), (words(body[:MAX_BODY]), 1)):
        for term in terms:
            count[term] += weight
    names = list(count)
    keys = hashed(names)
    in_title = set(top)
    n = np.array([min(count[t], MOST) | (IN_TITLE if t in in_title else 0) for t in names], dtype=np.uint8)
    order = np.argsort(keys, kind="stable")
    return keys[order].astype("<u4").tobytes(), n[order].tobytes()


def unpack(terms: bytes) -> np.ndarray:
    """The stored hashes as numbers."""
    keys = np.frombuffer(terms, dtype="<u4")
    return keys if sys.byteorder == "little" else keys.astype(np.uint32)


def asked(text: str) -> Counter[str]:
    """A résumé's words, each with how often it is used, without those every résumé has and without bare numbers: the 4
    of "4 years" says nothing."""
    return Counter(
        term
        for term, word in written(text)
        if term not in _RESUME and word.lower() not in _RESUME and re.search(r"[^\W\d_]", word)
    )


def kin(company: str, title: str) -> int:
    """One number for a company's postings with the same title, which differ only in place: the list shows one."""
    text = re.sub(r"[^a-z0-9]+", " ", company.lower()).strip() + "|" + re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big", signed=True)
