"""Every job's match row in memory, and the scoring of all of them for one person.

Rows live in blocks of at most BLOCK jobs. Reading never waits for writing: put() builds new blocks and swaps the
whole tuple at once, so a match that is under way keeps the one it started with.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from appa.match import wish, words
from appa.match.model import DIM, Model, reads, unit

BLOCK = 8192
K1, B = 1.2, 0.5  # BM25: how fast repeating a word stops helping, and how much long postings are held back
MOST_WORDS = 80  # a résumé's strongest words
TOO_COMMON = 0.2  # a word in more of the jobs than this says nothing about which one fits...
FEW = 50  # ...unless that is only a handful of jobs
LISTED = 300  # the best jobs that are shown
LIKE = 30  # the best matches by a first look: what they are called says what kind of job this person does...
SHARED = 0.06  # ...going by the words that more than this share of them have...
NAMES = 12  # ...the most telling ones only

# Every job here is for people starting out, so the level in "entry level nurse" says less than the nurse: a title that
# has it too comes a little higher. How each level is written, and how many of its words a title needs.
LEVELS = ((("grad", "graduat"), 1), (("junior", "jr"), 1), (("entry", "level"), 2))
LEVEL = 0.25  # what the level counts, beside the other words together

# How the parts add up (they are each 0 to 1). Measured in docs/matching.md.
FIRST = {"words": 0.25, "meaning": 0.25, "named": 0.5}  # the first look
RESUME = {"words": 0.2, "meaning": 0.1, "named": 0.35, "alike": 0.35}
WISH = {"title": 0.2, "wanted": 0.2, "wanted_named": 0.2}  # beside a résumé, which then counts the rest
WANT = {"title": 0.25, "wanted": 0.5, "wanted_named": 0.25}  # no résumé
BOTH = WISH | {name: share * (1 - sum(WISH.values())) for name, share in RESUME.items()}
# A part that is missing leaves its share to the next best one that says the same.
INSTEAD = {"named": "meaning", "meaning": "words", "wanted_named": "wanted", "wanted": "title"}
# Beside the rest: a job that says it is for new graduates is a surer thing than one that doesn't say who it is for, and
# an internship is mostly for people still studying. This only matters when someone looks at several levels at once.
SUITS = {"new_grad": 0.05, "unconfirmed": -0.05, "mixed": -0.05, "intern": -0.1}


@dataclass(frozen=True)
class Row:
    """One job as job_match stores it."""

    job_id: int
    kin: int
    terms: bytes
    counts: bytes
    vec: bytes | None  # the model's numbers for the posting...
    title_vec: bytes | None = None  # ...and for its title alone


@dataclass(frozen=True)
class Asked:
    """What one person brings: their résumé's words, what they want, and the model's numbers for both."""

    words: dict[str, int]  # the résumé's words (stems) and how often each is used
    meaning: np.ndarray | None = None  # the résumé's DIM numbers
    wants: tuple[tuple[str, ...], ...] = ()  # each thing they want, as stems
    wanted: np.ndarray | None = None  # one row of DIM numbers for each want
    unwanted: tuple[tuple[str, ...], ...] = ()  # each thing they don't want, as stems


@dataclass(frozen=True)
class Fit:
    """One job in the list, best first."""

    job_id: int
    score: float
    copies: int  # the company's other postings with this title that also passed the filters


class _Block:
    """Up to BLOCK jobs side by side. Their words are kept by word, so that a few can be looked up without passing over
    the rest: the jobs that have used[i] are row[first[i]] to row[first[i + 1]], and `counts` is how much it counts."""

    def __init__(self, rows: Sequence[Row]):
        """Lay the rows out."""
        self.ids = np.array([r.job_id for r in rows], dtype=np.int64)
        self.kin = np.array([r.kin for r in rows], dtype=np.int64)
        terms = words.unpack(b"".join(r.terms for r in rows))
        # each word with its place in one number: that sorts several times faster than argsort
        both = np.sort(terms.astype(np.uint64) << np.uint64(32) | np.arange(len(terms), dtype=np.uint64))
        terms, order = (both >> np.uint64(32)).astype(np.uint32), (both & np.uint64(0xFFFFFFFF)).astype(np.int64)
        self.row = np.repeat(np.arange(len(rows), dtype=np.uint16), [len(r.counts) for r in rows])[order]
        self.counts = np.frombuffer(b"".join(r.counts for r in rows), dtype=np.uint8)[order]
        begins = np.ones(len(terms) + 1, dtype=bool)
        begins[1:-1] = terms[1:] != terms[:-1]
        self.first = np.flatnonzero(begins)
        self.used = terms[self.first[:-1]]
        self.in_jobs = np.diff(self.first).astype(np.int32)  # how many live jobs have each word
        self.length = np.bincount(self.row, self.counts & words.MOST, minlength=len(rows)).astype(np.float32)
        self.vec, self.norm = _laid(r.vec for r in rows)
        self.title_vec, self.title_norm = _laid(r.title_vec for r in rows)
        at = np.flatnonzero(self.counts & words.IN_TITLE)
        self.title_terms = self.used[self._word(at)]  # the words of the titles...
        self.title_row = self.row[at].astype(np.int32)  # ...and whose they are
        self.live = np.ones(len(rows), dtype=bool)

    def _word(self, at: np.ndarray) -> np.ndarray:
        """Which word (of `used`) these places of `row` belong to."""
        return np.searchsorted(self.first, at, side="right") - 1

    def without(self, ids: np.ndarray) -> _Block:
        """The same block with these jobs switched off."""
        out = object.__new__(_Block)
        out.__dict__.update(self.__dict__)
        off = self.live & np.isin(self.ids, ids)
        out.live = self.live & ~off
        gone = self._word(np.flatnonzero(off[self.row]))
        out.in_jobs = self.in_jobs - np.bincount(gone, minlength=len(self.used)).astype(np.int32)
        return out

    def jobs_with(self, keys: np.ndarray) -> np.ndarray:
        """How many live jobs have each of these words."""
        at, has = self._find(keys)
        return np.where(has, self.in_jobs[at], 0) if len(self.used) else np.zeros(len(keys), dtype=np.int64)

    def places(self, keys: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Every use of these words in the live jobs: which job, which word, and how much it counts there."""
        at, has = self._find(keys)
        word = np.flatnonzero(has)
        begin, end = self.first[at[word]], self.first[at[word] + 1]
        all_of = [np.arange(b, e) for b, e in zip(begin, end, strict=True)]
        where = np.concatenate([np.zeros(0, dtype=np.int64), *all_of])
        row = self.row[where].astype(np.int64)
        on = self.live[row]
        return row[on], np.repeat(word, end - begin)[on], self.counts[where[on]]

    def _find(self, keys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Where each of these words is in `used`, and whether it is there."""
        if not len(self.used):
            return np.zeros(len(keys), dtype=np.int64), np.zeros(len(keys), dtype=bool)
        at = np.minimum(np.searchsorted(self.used, keys), len(self.used) - 1)
        return at, self.used[at] == keys

    def rows(self) -> list[Row]:
        """The live rows again, for packing blocks together."""
        order = np.argsort(self.row, kind="stable")  # by job, and each job's words ascending as before
        terms, counts = np.repeat(self.used, np.diff(self.first))[order], self.counts[order]
        at = np.concatenate([[0], np.cumsum(np.bincount(self.row, minlength=len(self.ids)))])
        return [
            Row(
                int(self.ids[i]), int(self.kin[i]), terms[at[i] : at[i + 1]].astype("<u4").tobytes(),
                counts[at[i] : at[i + 1]].tobytes(), self.vec[i].tobytes() if self.norm[i] else None,
                self.title_vec[i].tobytes() if self.title_norm[i] else None,
            )
            for i in np.flatnonzero(self.live)
        ]  # fmt: skip


def _laid(vecs: Iterable[bytes | None]) -> tuple[np.ndarray, np.ndarray]:
    """The model's numbers as rows, and each row's length: 0 where the model hasn't read it yet."""
    rows = np.frombuffer(b"".join(v or bytes(DIM) for v in vecs), dtype=np.int8).reshape(-1, DIM)
    return rows, np.linalg.norm(rows.astype(np.float32), axis=1)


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

    def match(
        self, asked: Asked, allowed: np.ndarray, suits: np.ndarray | None = None, most: int = LISTED
    ) -> list[Fit]:
        """The best jobs for one person among `allowed` (job ids, ascending), best first, one for each company and
        title, without those whose title is what they don't want. `suits`: what to add to each allowed job's score.
        Which jobs are allowed doesn't change a score."""
        blocks = self._blocks
        ids = np.concatenate([np.zeros(0, np.int64), *(b.ids for b in blocks)])
        live = np.concatenate([np.zeros(0, bool), *(b.live for b in blocks)])
        chosen = live & np.isin(ids, allowed)
        if not chosen.any():
            return []
        kin = np.concatenate([b.kin for b in blocks])
        want = dict.fromkeys((t for w in asked.wants for t in _parted(w)[0]), 1)
        refused = {t for w in asked.unwanted for t in w}
        hits = _Hits(blocks, asked.words or want, {*want, *refused, *(w for names, _ in LEVELS for w in names)})
        for unwanted in asked.unwanted:
            chosen &= ~hits.named(unwanted)
        parts = {"words": hits.bm25()}
        if asked.wants:
            parts["title"] = hits.in_titles(asked.wants)
        for name, vec, norm, person in (
            ("meaning", "vec", "norm", None if asked.meaning is None else asked.meaning[None]),
            ("named", "title_vec", "title_norm", None if asked.meaning is None else asked.meaning[None]),
            ("wanted", "vec", "norm", asked.wanted),
            ("wanted_named", "title_vec", "title_norm", asked.wanted),
        ):
            if person is not None and len(person):
                parts[name] = _near([(getattr(b, vec), getattr(b, norm)) for b in blocks], person)
        parts = _scaled(parts, live)
        if not asked.words:
            parts.setdefault("wanted", parts["words"])  # without the model, the wish's words in the posting's text
        else:
            first = _sum(parts, FIRST)
            among = np.flatnonzero(live & (first > 0))
            if len(among) > 100 * LIKE:  # sorting all of them takes long, and a title seldom has so many copies
                among = among[np.argpartition(-first[among], 100 * LIKE)[: 100 * LIKE]]
            like, _ = _best(first, kin, ids, among, LIKE)
            parts["alike"] = _alike(blocks, like, first[like])
        score = _sum(parts, WANT if not asked.words else BOTH if asked.wants else RESUME)
        fits = np.flatnonzero(chosen & (score > 0))
        if suits is not None:
            score[fits] += suits[np.searchsorted(allowed, ids[fits])]
        best, copies = _best(score, kin, ids, fits, most)
        return [Fit(int(ids[i]), round(float(score[i]), 4), int(n) - 1) for i, n in zip(best, copies, strict=True)]


def _best(
    score: np.ndarray, kin: np.ndarray, ids: np.ndarray, among: np.ndarray, most: int
) -> tuple[np.ndarray, np.ndarray]:
    """The `most` best of these jobs, best first (of two alike, the newer), one for each company and title, and how many
    each stands for."""
    at = among[np.lexsort((-ids[among], -score[among]))]
    _, first, size = np.unique(kin[at], return_index=True, return_counts=True)
    order = np.argsort(first)[:most]
    return at[first[order]], size[order]


def _alike(blocks: Sequence[_Block], like: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """How much each job's title has of what the jobs in `like` are called: the words many of them share, counting the
    more the rarer they are in titles. Someone whose best matches are nearly all "Forward Deployed Engineer" is one."""
    term = np.concatenate([b.title_terms for b in blocks])
    offset = np.cumsum([0, *(len(b.ids) for b in blocks)])
    row = np.concatenate([b.title_row + at for b, at in zip(blocks, offset, strict=False)])
    live = np.concatenate([b.live for b in blocks])
    term, row = term[live[row]], row[live[row]]
    out = np.zeros(offset[-1])
    share = np.zeros(offset[-1])
    share[like] = weight / max(weight.sum(), 1e-9)
    theirs = share[row] > 0
    if not theirs.any():
        return out
    known, word = np.unique(term[theirs], return_inverse=True)
    shared = np.bincount(word, share[row[theirs]])
    at = np.minimum(np.searchsorted(known, term), len(known) - 1)
    has = known[at] == term
    usual = np.bincount(at[has], minlength=len(known)) / live.sum()
    worth = np.where(shared > SHARED, shared * np.maximum(np.log(shared / usual), 0), 0)
    if len(worth) > NAMES:
        worth[np.argsort(-worth)[NAMES:]] = 0
    out = np.bincount(row[has], worth[at[has]], minlength=len(out))
    return out / out.max() if out.max() > 0 else out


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
        found = [b.places(keys[kept]) for b in blocks]
        offset = np.cumsum([0, *(len(b.ids) for b in blocks)])
        self.job = np.concatenate([row + at for (row, _, _), at in zip(found, offset, strict=False)])
        self.word = np.concatenate([word for _, word, _ in found])
        count = np.concatenate([n for _, _, n in found])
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

    def named(self, stems: Sequence[str]) -> np.ndarray:
        """Whether each job's title has all of these words."""
        return self._titles(np.isin(self.names, stems).astype(float)) >= len(set(stems))

    def _titles(self, worth: np.ndarray) -> np.ndarray:
        """For each job, what the words in its title are worth together."""
        return np.bincount(self.job[self.title], worth[self.word[self.title]], minlength=len(self.length))


def _weights(uses: Sequence[int], rare: np.ndarray) -> np.ndarray:
    """How much each word matters for a person who uses it so often: rarer and more often used is more, and only the
    strongest count."""
    out = np.array([min(1 + math.log(n), 2.5) if n else 0.0 for n in uses]) * rare
    if np.count_nonzero(out) > MOST_WORDS:
        out[np.argsort(-out)[MOST_WORDS:]] = 0
    return out


def _near(rows: Iterable[tuple[np.ndarray, np.ndarray]], asked: np.ndarray) -> np.ndarray:
    """How close each job is to the nearest of `asked` (-1 to 1); not a number where the model hasn't read the job.
    `rows`: the jobs' numbers and their lengths, a block at a time."""
    out = []
    for vec, norm in rows:
        with np.errstate(invalid="ignore", divide="ignore"):
            out.append((vec.astype(np.float32) @ asked.T).max(axis=1) / norm)
    return np.concatenate(out)


def _scaled(parts: dict[str, np.ndarray], live: np.ndarray) -> dict[str, np.ndarray]:
    """The parts on one scale: the best live job is 1. Even unrelated texts are somewhat close in meaning, so there the
    usual job is 0."""
    out = {}
    for name, value in parts.items():
        known = live & np.isfinite(value)
        if name == "title" or not known.any():  # already a share of the title
            out[name] = value
            continue
        usual = 0.0 if name == "words" else value[known].mean()
        top = value[known].max()
        out[name] = np.clip((value - usual) / (top - usual), 0, 1) if top > usual else value * 0
    return out


def _sum(parts: dict[str, np.ndarray], shares: dict[str, float]) -> np.ndarray:
    """The parts added up. One that is missing, for every job (no model) or for one (the model hasn't read it yet), is
    replaced by the one INSTEAD names."""
    total = np.zeros(len(next(iter(parts.values()))))
    for name, share in shares.items():
        value = parts.get(name)
        while value is None or not np.isfinite(value).all():
            name = INSTEAD[name]
            other = parts.get(name)
            if other is not None:
                value = other if value is None else np.where(np.isfinite(value), value, other)
        total += share * value
    return total


# ---- the two sides ----------------------------------------------------------------------------------------------


def _parted(want: Sequence[str]) -> tuple[list[str], list[tuple[tuple[str, ...], int]]]:
    """What someone wants without its level, and the levels it names: "entry-level nurse" is a nurse. A wish that is
    only a level is taken as it is, and "data entry" names no level."""
    levels = [(names, n) for names, n in LEVELS if len({*names}.intersection(want)) >= n]
    said = {"new", "graduate", *(name for names, _ in levels for name in names)}
    main = [t for i, t in enumerate(want) if not said.issuperset(t.split("-")) or t in want[:i]]
    return (list(dict.fromkeys(main)), levels) if main else (list(dict.fromkeys(want)), [])


def person(resume: str, model: Model | None) -> Asked:
    """Read a résumé."""
    lines = [line if line.endswith((".", ":")) else line + "." for line in map(str.strip, resume.split("\n")) if line]
    mine = words.asked(resume)
    return Asked(words=mine, meaning=model.ask(" ".join(lines)) if model and mine else None)


def wishing(asked: Asked, want: str, model: Model | None) -> Asked:
    """The same person, wanting this."""
    wanted, unwanted = wish.read(want)
    return replace(
        asked,
        wants=tuple(tuple(wish.kind(k)) for k in wanted),  # "entry level data entry" has a word twice
        wanted=np.stack([model.ask(wish.plain(k)) for k in wanted]) if model and wanted else None,
        unwanted=tuple(tuple(wish.kind(k)) for k in unwanted),
    )


def ask(resume: str, want: str, model: Model | None) -> Asked:
    """Read what the person brought."""
    return wishing(person(resume, model), want, model)


def job_row(job_id: int, company: str, title: str, points: list[str], body: str) -> tuple[Row, str]:
    """A job's row without the model's numbers, and what the model should read for them."""
    terms, counts = words.pack(title, points, body)
    return Row(job_id, words.kin(company, title), terms, counts, None), reads(title, points, body)


__all__ = ["SUITS", "Asked", "Board", "Fit", "Row", "ask", "job_row", "person", "unit", "wishing"]
