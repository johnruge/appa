"""Every job's match row in memory, and the scoring of all of them for one person.

Rows live in blocks of at most BLOCK jobs. Reading never waits for writing: put() builds new blocks and swaps the
whole tuple at once, so a match that is under way keeps the one it started with.
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass

import numpy as np

from appa.match import words
from appa.match.model import DIM, Model, reads, unit

BLOCK = 8192
K1, B = 1.2, 0.5  # BM25: how fast repeating a word stops helping, and how much long postings are held back
MOST_WORDS = 80  # a résumé's strongest words
TOO_COMMON = 0.2  # a word in more of the jobs than this says nothing about which one fits...
FEW = 50  # ...unless that is only a handful of jobs
MOST_WANTS = 5  # "data analyst, business analyst" is two
LISTED = 300  # the best jobs that are shown
WHY = 4  # words that say why a job is in the list...
# ...and never these: they are rare enough to count, but tell the reader nothing.
_DULL = frozenset("ran wrote write went moved mostly anything replaced computer science ms m b.s m.s b.a m.a".split())

# Every job here is for people starting out, so the level in "entry level nurse" says less than the nurse: a title that
# has it too comes a little higher. How each level is written, and how many of its words a title needs.
LEVELS = ((("grad", "graduat"), 1), (("junior", "jr"), 1), (("entry", "level"), 2))
LEVEL = 0.25  # what the level counts, beside the other words together
# "it" is the trade ("it support") unless it is the pronoun ("I enjoy it", "it has to be remote").
_IT = (
    r"(?<!\bdo )(?<!\bmake )(?<!\blike )(?<!\blove )(?<!\benjoy )\bit\b"
    r"(?!['\u2019]|\s+(?:is|has|was|can|will|would|should|could|must|needs|pays|to|be)\b)"
)

# How the parts add up (they are each 0 to 1). Measured in docs/matching.md.
BOTH = {"words": 0.25, "meaning": 0.25, "title": 0.25, "wanted": 0.25}
RESUME = {"words": 0.5, "meaning": 0.5}
WANT = {"words": 0.25, "wanted": 0.25, "title": 0.5}


@dataclass(frozen=True)
class Row:
    """One job as job_match stores it."""

    job_id: int
    kin: int
    terms: bytes
    counts: bytes
    vec: bytes | None


@dataclass(frozen=True)
class Asked:
    """What one person brings: their résumé's words, what they want, and the model's numbers for both."""

    words: dict[str, int]  # the résumé's words (stems) and how often each is used
    wants: tuple[tuple[str, ...], ...]  # each thing they want, as stems
    written: dict[str, str]  # each stem as they wrote the word
    meaning: np.ndarray | None  # the résumé's DIM numbers
    wanted: np.ndarray | None  # one row of DIM numbers for each want


@dataclass(frozen=True)
class Fit:
    """One job in the list, best first."""

    job_id: int
    score: float
    why: tuple[str, ...]  # the person's words the posting also has, strongest first
    copies: int  # the company's other postings with this title that also passed the filters


class _Block:
    """Up to BLOCK jobs side by side: all their words in one long array, each job's from starts[i] to starts[i + 1]."""

    def __init__(self, rows: Sequence[Row]):
        """Lay the rows out."""
        self.ids = np.array([r.job_id for r in rows], dtype=np.int64)
        self.kin = np.array([r.kin for r in rows], dtype=np.int64)
        self.starts = np.concatenate([[0], np.cumsum([len(r.counts) for r in rows])]).astype(np.int64)
        self.terms = words.unpack(b"".join(r.terms for r in rows))
        self.counts = np.frombuffer(b"".join(r.counts for r in rows), dtype=np.uint8)
        used = (self.counts & words.MOST).astype(np.float32)
        ended = np.concatenate([used, np.zeros(1, used.dtype)])  # a job without words may start at the very end
        self.length = np.add.reduceat(ended, self.starts[:-1]) * (np.diff(self.starts) > 0)
        self.vec = np.frombuffer(b"".join(r.vec or bytes(DIM) for r in rows), dtype=np.int8).reshape(-1, DIM)
        self.norm = np.linalg.norm(self.vec.astype(np.float32), axis=1)  # 0: the model hasn't read it yet
        self.live = np.ones(len(rows), dtype=bool)
        self.used, n = np.unique(self.terms, return_counts=True)  # each word...
        self.in_jobs = n.astype(np.int32)  # ...and how many live jobs have it

    def without(self, ids: np.ndarray) -> _Block:
        """The same block with these jobs switched off."""
        out = object.__new__(_Block)
        out.__dict__.update(self.__dict__)
        off = self.live & np.isin(self.ids, ids)
        out.live = self.live & ~off
        gone, n = np.unique(self.terms[np.repeat(off, np.diff(self.starts))], return_counts=True)
        out.in_jobs = self.in_jobs.copy()
        out.in_jobs[np.searchsorted(self.used, gone)] -= n
        return out

    def jobs_with(self, keys: np.ndarray) -> np.ndarray:
        """How many live jobs have each of these words."""
        if not len(self.used):
            return np.zeros(len(keys), dtype=np.int64)
        at = np.minimum(np.searchsorted(self.used, keys), len(self.used) - 1)
        return np.where(self.used[at] == keys, self.in_jobs[at], 0)

    def rows(self) -> list[Row]:
        """The live rows again, for packing blocks together."""
        at = self.starts
        return [
            Row(
                int(self.ids[i]), int(self.kin[i]), self.terms[at[i] : at[i + 1]].tobytes(),
                self.counts[at[i] : at[i + 1]].tobytes(), self.vec[i].tobytes() if self.norm[i] else None,
            )
            for i in np.flatnonzero(self.live)
        ]  # fmt: skip


class Board:
    """All the jobs' rows."""

    def __init__(self):
        """Empty."""
        self._blocks: tuple[_Block, ...] = ()

    def __len__(self) -> int:
        """How many jobs it holds."""
        return sum(int(b.live.sum()) for b in self._blocks)

    def ids(self) -> set[int]:
        """The jobs it holds."""
        return {int(i) for b in self._blocks for i in b.ids[b.live]}

    def put(self, rows: Sequence[Row]) -> None:
        """Add jobs, or replace the rows of jobs it has."""
        if not rows:
            return
        rows = list({r.job_id: r for r in rows}.values())
        blocks = self._off([r.job_id for r in rows])
        blocks += [_Block(rows[at : at + BLOCK]) for at in range(0, len(rows), BLOCK)]
        self._blocks = tuple(self._packed(blocks))

    def drop(self, ids: Collection[int]) -> None:
        """Forget jobs."""
        if ids:
            self._blocks = tuple(self._packed(self._off(ids)))

    def _off(self, ids: Collection[int]) -> list[_Block]:
        """The blocks with these jobs switched off."""
        gone = np.array(sorted(ids), dtype=np.int64)
        return [b.without(gone) if np.isin(b.ids, gone).any() else b for b in self._blocks]

    @staticmethod
    def _packed(blocks: list[_Block]) -> list[_Block]:
        """The blocks without the space of jobs that are gone, once that is a quarter of a block, and small blocks put
        together once there are several, so that both the memory and the number of blocks stay low."""
        blocks = [b for b in blocks if b.live.any()]
        blocks = [_Block(b.rows()) if len(b.ids) > BLOCK / 8 and b.live.mean() < 0.75 else b for b in blocks]
        small = sorted((b for b in blocks if len(b.ids) < BLOCK / 2), key=lambda b: len(b.ids))
        if len(small) < 8:
            return blocks
        out = [b for b in blocks if len(b.ids) >= BLOCK / 2]
        while small:  # one at a time, as the rows are in memory twice meanwhile
            rows: list[Row] = []
            while small and len(rows) + len(small[0].ids) <= BLOCK:
                rows += small.pop(0).rows()
            out.append(_Block(rows))
        return out

    # ---- scoring --------------------------------------------------------------------------------------------

    def match(self, asked: Asked, allowed: np.ndarray, most: int = LISTED) -> list[Fit]:
        """The best jobs for one person among `allowed` (job ids), best first, one for each company and title."""
        blocks = self._blocks
        keep = [b.live & np.isin(b.ids, allowed) for b in blocks]
        if not any(k.any() for k in keep):
            return []
        want = dict.fromkeys((t for w in asked.wants for t in _parted(w)[0]), 1)
        hits = _Hits(blocks, asked.words or want, {*want, *(w for names, _ in LEVELS for w in names)})
        parts = {"words": hits.bm25()}
        if asked.wants:
            parts["title"] = hits.in_titles(asked.wants)
        if asked.meaning is not None:
            parts["meaning"] = _near(blocks, asked.meaning[None])
        if asked.wanted is not None and len(asked.wanted):
            parts["wanted"] = _near(blocks, asked.wanted)
        shares = WANT if not asked.words else BOTH if asked.wants else RESUME
        chosen = np.concatenate(keep)
        score = _sum(parts, shares, chosen, np.concatenate([b.live for b in blocks]))

        ids = np.concatenate([b.ids for b in blocks])
        kin = np.concatenate([b.kin for b in blocks])
        at = np.flatnonzero(chosen & (score > 0))
        at = at[np.lexsort((-ids[at], -score[at]))]  # best first; of two alike, the newer
        _, first, size = np.unique(kin[at], return_index=True, return_counts=True)
        order = np.argsort(first)[:most]
        best = at[first[order]]
        why = hits.why(best, asked.written)
        return [
            Fit(int(ids[i]), round(float(score[i]), 4), w, int(n) - 1)
            for i, w, n in zip(best, why, size[order], strict=True)
        ]


class _Hits:
    """Where the words that count for a person are in the jobs: for each place, which word, which job, and how much it
    counts there. The words are chosen first, by how many jobs each is in: noting down every place of every common
    word of a long résumé would take more memory than the server has."""

    def __init__(self, blocks: Sequence[_Block], asked: dict[str, int], want: Iterable[str]):
        """Find the strongest of the words in `asked` (stems, and how often each is used) and every one in `want`."""
        want = set(want)
        names = list(dict.fromkeys([*asked, *want]))
        keys = words.hashed(names)
        in_jobs = np.sum([b.jobs_with(keys) for b in blocks], axis=0)
        live = np.concatenate([b.live for b in blocks])
        self.length = np.concatenate([b.length for b in blocks])
        self.jobs = int(live.sum())
        rare = np.log1p((self.jobs - in_jobs + 0.5) / (in_jobs + 0.5)) * (in_jobs > 0)
        telling = in_jobs < max(TOO_COMMON * self.jobs, FEW)
        weight = _weights([asked.get(name, 0) if t else 0 for name, t in zip(names, telling, strict=True)], rare)

        kept = [i for i, name in enumerate(names) if weight[i] > 0 or (name in want and in_jobs[i])]
        self.names = [names[i] for i in kept]
        self.rare, self.weight = rare[kept], weight[kept]
        found = list(_found(blocks, self.names))
        none = np.zeros(0, dtype=np.int64)
        self.job, self.word = (np.concatenate([none, *(f[n] for f in found)]) for n in (0, 1))
        count = np.concatenate([none.astype(np.uint8), *(f[2] for f in found)])
        self.title = (count & words.IN_TITLE) > 0
        used = (count & words.MOST).astype(np.float64)
        usual = self.length[live].sum() / max(self.jobs, 1)
        self.pull = used * (K1 + 1) / (used + K1 * (1 - B + B * self.length[self.job] / max(usual, 1e-9)))

    def bm25(self) -> np.ndarray:
        """Each job's word score. Rarity counts on both sides, as in tf-idf."""
        return np.bincount(self.job, (self.weight * self.rare)[self.word] * self.pull, minlength=len(self.length))

    def in_titles(self, wants: Iterable[Sequence[str]]) -> np.ndarray:
        """For each job, how much of the best-matching want its title has, rare words counting more."""
        best = np.zeros(len(self.length))
        for want in wants:
            main, levels = _parted(want)
            mine = np.where(np.isin(self.names, main), self.rare, 0)  # (a word no job has says nothing)
            if mine.sum() > 0:
                got = self._titles(mine) / mine.sum()
                for names, needed in levels:
                    has = self._titles(np.isin(self.names, names).astype(float)) >= needed
                    got = got + LEVEL / len(levels) * (has & (got > 0))
                best = np.maximum(best, got / (1 + LEVEL if levels else 1))
        return best

    def _titles(self, worth: np.ndarray) -> np.ndarray:
        """For each job, what the words in its title are worth together."""
        return np.bincount(self.job[self.title], worth[self.word[self.title]], minlength=len(self.length))

    def why(self, jobs: np.ndarray, written: dict[str, str]) -> list[tuple[str, ...]]:
        """For each of these jobs, the person's words that brought it up most."""
        value = (self.weight * self.rare)[self.word] * self.pull
        mine = np.isin(self.job, jobs) & (value > 0)
        by_job: dict[int, list[tuple[float, str]]] = {}
        for job, word, v in zip(self.job[mine].tolist(), self.word[mine].tolist(), value[mine].tolist(), strict=True):
            by_job.setdefault(job, []).append((-v, written[self.names[word]]))
        out = []
        for job in jobs.tolist():
            told: list[str] = []
            for _, word in sorted(by_job.get(job, ())):
                low = word.lower()
                if low in _DULL or any(low in t.lower() or t.lower() in low for t in told):
                    continue  # not both "CI/CD" and "CD"
                told.append(word)
            out.append(tuple(told[:WHY]))
        return out


def _found(blocks: Iterable[_Block], names: list[str]) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Every use of `names` (stems) in the live jobs, a block at a time: which job (counted over all blocks), which
    name, and its count."""
    keys = words.hashed(names)
    order = np.argsort(keys)
    sorted_keys = keys[order]
    likely = np.zeros(1 << 16, dtype=bool)  # by the hash's low half: passes over nearly every other word at once
    likely[keys & 0xFFFF] = True
    offset = 0
    for b in blocks:
        if len(keys):
            at = np.flatnonzero(likely[b.terms & 0xFFFF])
            found = np.minimum(np.searchsorted(sorted_keys, b.terms[at]), len(keys) - 1)
            same = sorted_keys[found] == b.terms[at]
            at, found = at[same], found[same]
            row = np.searchsorted(b.starts, at, side="right") - 1
            on = b.live[row]
            yield row[on] + offset, order[found[on]], b.counts[at[on]]
        offset += len(b.ids)


def _weights(uses: Sequence[int], rare: np.ndarray) -> np.ndarray:
    """How much each word matters for a person who uses it so often: rarer and more often used is more, and only the
    strongest count."""
    out = np.array([min(1 + math.log(n), 2.5) if n else 0.0 for n in uses]) * rare
    if np.count_nonzero(out) > MOST_WORDS:
        out[np.argsort(-out)[MOST_WORDS:]] = 0
    return out


def _near(blocks: Iterable[_Block], asked: np.ndarray) -> np.ndarray:
    """How close each job is to the nearest of `asked` (-1 to 1); not a number where the model hasn't read the job."""
    out = []
    for b in blocks:
        with np.errstate(invalid="ignore", divide="ignore"):
            out.append((b.vec.astype(np.float32) @ asked.T).max(axis=1) / b.norm)
    return np.concatenate(out)


def _sum(parts: dict[str, np.ndarray], shares: dict[str, float], chosen: np.ndarray, live: np.ndarray) -> np.ndarray:
    """The parts put on one scale (the best of the chosen jobs is 1) and added up. A part that is missing, for every job
    (no model) or for one (the model hasn't read it yet), leaves its share to the words that say the same."""
    scaled = {}
    for name, value in parts.items():
        if name in ("meaning", "wanted"):  # even unrelated texts are somewhat close: the usual job is 0
            known = live & np.isfinite(value)
            usual = value[known].mean() if known.any() else 0.0
        else:
            usual = 0.0
        top = np.nanmax(np.where(chosen & np.isfinite(value), value, -np.inf))
        scaled[name] = np.clip((value - usual) / (top - usual), 0, 1) if top > usual else np.zeros(len(value))
        if name == "title":
            scaled[name] = value  # already a share of the title
        scaled[name] = np.where(np.isfinite(value), scaled[name], np.nan)
    total = np.zeros(len(chosen))
    for name, share in shares.items():
        instead = scaled["title" if name == "wanted" else "words"]
        value = scaled.get(name, instead)
        total += share * np.where(np.isfinite(value), value, instead)
    return total


# ---- the two sides ----------------------------------------------------------------------------------------------


def wants(text: str) -> list[str]:
    """What someone says they want, one kind of job each: "ML engineer, data analyst or MLOps" is three."""
    text = re.sub(_IT + r"|^\s*or\b", lambda m: m.group().upper(), text, flags=re.I)  # "it support", "or nurse"
    # "or" parts two wishes only between them: "OR nurse" is an operating room nurse
    parts = re.split(r"[,;\n|]|(?<=[^\s,;|])\s+or\s+", text, flags=re.I)
    out = [" ".join(p.split()) for p in parts]
    return [p for p in out if words.words(p)][:MOST_WANTS]


def _parted(want: Sequence[str]) -> tuple[list[str], list[tuple[tuple[str, ...], int]]]:
    """What someone wants without its level, and the levels it names: "entry-level nurse" is a nurse. A wish that is
    only a level is taken as it is, and "data entry" names no level."""
    levels = [(names, n) for names, n in LEVELS if len({*names}.intersection(want)) >= n]
    said = {"new", "graduate", *(name for names, _ in levels for name in names)}
    main = [t for i, t in enumerate(want) if not said.issuperset(t.split("-")) or t in want[:i]]
    return (list(dict.fromkeys(main)), levels) if main else (list(dict.fromkeys(want)), [])


def ask(resume: str, want: str, model: Model | None) -> Asked:
    """Read what the person brought."""
    kinds = wants(want)
    lines = [line if line.endswith((".", ":")) else line + "." for line in map(str.strip, resume.split("\n")) if line]
    mine = words.asked(resume)
    return Asked(
        words=mine,
        written=dict(reversed(words.written("\n".join([resume, *kinds])))),  # a word's first use is kept
        wants=tuple(tuple(words.words(k)) for k in kinds),  # "entry level data entry" has a word twice
        meaning=model.ask(" ".join(lines)) if model and mine else None,
        wanted=np.stack([model.ask(k) for k in kinds]) if model and kinds else None,
    )


def job_row(job_id: int, company: str, title: str, points: list[str], body: str) -> tuple[Row, str]:
    """A job's row without the model's numbers, and what the model should read for them."""
    terms, counts = words.pack(title, points, body)
    return Row(job_id, words.kin(company, title), terms, counts, None), reads(title, points, body)


__all__ = ["Asked", "Board", "Fit", "Row", "ask", "job_row", "unit", "wants"]
