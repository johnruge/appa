"""How a title query is understood: its words, level words, aliases, typo fixes and the tsquery.

read() is pure (no database). Typo fixes come from the database (see find.py) and are passed back in,
so the same function explains the query to the person and builds what Postgres runs.

The tsquery text is built only from cleaned words (letters, digits, + and #), each one quoted, and is
always passed to Postgres as a bound parameter, never pasted into SQL.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

from appa.core.normalize import search_text
from appa.search import aliases as table

MAX_CHARS = 200  # longer queries are cut here
MAX_WORDS = 12  # and to this many words

_CLEAN = re.compile(r"^[a-z0-9+#]+$")
_PLAIN = re.compile(r"^[a-z0-9]+$")  # a word full-text search keeps whole (no + or #)
_HAS_ALNUM = re.compile(r"[a-z0-9]")
_LEVEL_LABELS = {"new_grad": "new grad", "entry": "entry level", "intern": "intern"}
_REVERSE = table.reverse()


@dataclass(frozen=True)
class Reading:
    """What we understood from a query, shown to the person as "how we read your search"."""

    q: str  # the query after normalizing
    words: tuple[str, ...] = ()  # the words matched against titles (level words removed)
    levels: tuple[str, ...] = ()  # levels the query's level words asked for
    level_words: tuple[str, ...] = ()  # the level phrases removed from the title match
    aliases: tuple[tuple[str, str], ...] = ()  # (what was typed, another form also searched)
    corrections: dict[str, list[str]] = field(default_factory=dict)  # typed word -> spellings also searched
    related: tuple[str, ...] = ()  # opt-in suggestions, never merged into results
    tsquery: str = ""  # the full-text query ('' when there are no title words)
    prefix: str = ""  # the last word when it is still being typed (searched as a prefix)
    completions: tuple[str, ...] = ()  # title words that start with the prefix, also searched
    symbols: tuple[str, ...] = ()  # words with + or # ("c++", "c#"): the title must have them as written
    fuzzy: bool = False  # set by find(): few exact matches, so close titles were added (and labelled)
    alias_version: int = table.VERSION
    summary: str = ""

    @property
    def text(self) -> str:
        """The title words as one string (used by the fuzzy fallback)."""
        return " ".join(self.words)


def _words(q: str | None) -> list[str]:
    """The query's normalized words, at most MAX_WORDS, dropping pieces with no letter or digit."""
    norm = search_text((q or "")[:MAX_CHARS])
    return [w for w in norm.split() if _HAS_ALNUM.search(w)][:MAX_WORDS]


def _split_levels(words: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Separate level phrases ("new grad", "intern") from title words: (title words, levels, phrases)."""
    rest, levels, phrases = [], [], []
    i = 0
    while i < len(words):
        two = " ".join(words[i : i + 2])
        if i + 1 < len(words) and two in table.LEVEL_WORDS:
            phrase, step = two, 2
        elif words[i] in table.LEVEL_WORDS:
            phrase, step = words[i], 1
        else:
            rest.append(words[i])
            i += 1
            continue
        level = table.LEVEL_WORDS[phrase]
        if level not in levels:
            levels.append(level)
        phrases.append(phrase)
        i += step
    return rest, levels, phrases


def _others(key: str) -> list[str]:
    """Every equivalent form of a word or phrase, both ways (fde -> forward deployed engineer and back)."""
    out = list(table.EQUIVALENT.get(key, ())) + list(_REVERSE.get(key, ()))
    return [o for o in dict.fromkeys(out) if o != key]


def _phrase(span: list[str], primary) -> str:
    """The first reading of a multi-word span that has an equivalent form, or ''."""
    forms = [[primary(w), *(o for o in _others(primary(w)) if " " not in o)] for w in span]
    for combo in itertools.product(*forms):
        if _others(" ".join(combo)):
            return " ".join(combo)
    return ""


def _term(s: str, prefix: bool) -> str:
    """One quoted tsquery term; the caller guarantees s is clean."""
    return f"'{s}':*" if prefix else f"'{s}'"


def _clean(spellings: list[str]) -> list[str]:
    """Only spellings made of safe word characters, without repeats."""
    return [s for s in dict.fromkeys(spellings) if _CLEAN.match(s) and _HAS_ALNUM.search(s)]


def read(
    q: str | None,
    fixes: dict[str, list[str]] | None = None,
    use_level_words: bool = True,
    completions: list[str] | None = None,
) -> Reading:
    """Read a title query: level words become levels; aliases, typo fixes and completions of the last,
    half-typed word are ORed with what was typed."""
    fixes = fixes or {}
    words = _words(q)
    if use_level_words:
        rest, levels, phrases = _split_levels(words)
    else:
        rest, levels, phrases = list(words), [], []
    # Search-as-you-type: the last word is a prefix unless the query ends in a space or it was a level word.
    prefix_last = bool(rest) and bool(q) and not q[-1].isspace() and words[-1] == rest[-1] and len(rest[-1]) >= 2
    completions = _clean(list(completions or [])) if prefix_last else []

    def primary(w: str) -> str:
        """The word as aliases see it: its best typo fix if it has one."""
        return fixes[w][0] if fixes.get(w) else w

    groups: list[str] = []
    related: list[str] = []
    pairs: list[tuple[str, str]] = []
    i = 0
    while i < len(rest):
        # The longest phrase (up to 3 words) that has an equivalent form; else one word.
        # A word's one-word forms count too, so "fwd deployed eng" is seen as "forward deployed engineer".
        for n in (3, 2, 1):
            span = rest[i : i + n]
            if len(span) < n:
                continue
            key = _phrase(span, primary) if n > 1 else primary(rest[i])
            if n == 1 or key:
                break
        others = _others(key)
        for o in others:
            pairs.append((key, o))
        for k in (key, *others):
            related += table.RELATED.get(k, ())
        word_terms = []
        for j, w in enumerate(span):
            is_last = i + j == len(rest) - 1
            spellings = [w, *fixes.get(w, []), *(completions if is_last else [])]
            if n == 1:
                spellings += [o for o in others if " " not in o]
            else:
                singles = [o for o in _others(primary(w)) if " " not in o]
                spellings += singles
                pairs += [(primary(w), o) for o in singles]
            # Full-text search drops + and #, so "c++" is only "c": never a prefix (it would match every
            # c-word); find() checks the symbol word itself against the title.
            terms = [_term(s, prefix_last and is_last and s == w and bool(_PLAIN.match(s))) for s in _clean(spellings)]
            if terms:
                word_terms.append(terms[0] if len(terms) == 1 else "(" + " | ".join(terms) + ")")
        alts = [" & ".join(word_terms)] if word_terms else []
        for o in others:
            parts = _clean(o.split())
            if (n > 1 or " " in o) and parts:
                alts.append(" & ".join(_term(p, False) for p in parts))
        if alts:
            groups.append(alts[0] if len(alts) == 1 else "(" + " | ".join(f"({a})" for a in alts) + ")")
        i += n

    for n in (3, 2, 1):
        for k in range(len(rest) - n + 1):
            related += table.RELATED.get(" ".join(primary(w) for w in rest[k : k + n]), ())
    corrections = {w: list(fixes[w]) for w in rest if fixes.get(w)}

    reading = Reading(
        q=" ".join(words),
        words=tuple(rest),
        levels=tuple(levels),
        level_words=tuple(phrases),
        aliases=tuple(dict.fromkeys(pairs)),
        corrections=corrections,
        related=tuple(r for r in dict.fromkeys(related) if r != " ".join(rest)),
        tsquery=" & ".join(groups),
        prefix=rest[-1] if prefix_last else "",
        completions=tuple(completions),
        symbols=tuple(dict.fromkeys(w for w in rest if _CLEAN.match(w) and not _PLAIN.match(w))),
    )
    return _with_summary(reading)


def _with_summary(r: Reading) -> Reading:
    """The reading with a one-line summary: 'title = fwd deployed engineer · fwd = forward · level = intern'."""
    from dataclasses import replace

    parts = []
    if r.words:
        parts.append("title = " + r.text)
    parts += [f"{w} -> {', '.join(f)}" for w, f in r.corrections.items()]
    if r.aliases:
        parts.append("also searched: " + ", ".join(dict.fromkeys(b for _, b in r.aliases)))
    parts += ["level = " + _LEVEL_LABELS[lv] for lv in r.levels]
    if r.fuzzy:
        parts.append("close matches included")
    return replace(r, summary=" · ".join(parts))


def mark_fuzzy(r: Reading) -> Reading:
    """The same reading, noting that close (fuzzy) title matches were added."""
    from dataclasses import replace

    return _with_summary(replace(r, fuzzy=True))
