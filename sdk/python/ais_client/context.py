"""Fit evidence into a context budget without rewriting it.

`pack` keeps whole passages, verbatim, chosen for a question under a byte budget. It never
paraphrases, so every quoted byte can be checked against its source digest. What was left out is
listed with its digest and size, so the reader can ask for it instead of guessing. Ranking is
Okapi BM25 (Robertson and Zaragoza 2009) over words and identifier parts, on this machine only.

Selection is lexical: a passage that answers with other words can be missed. `missing_terms`
says which words of the question no kept passage contains.
"""

import re
from collections import Counter
from hashlib import sha256
from math import log
from typing import Any

K1, B = 1.2, 0.75
SPLIT = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
WORD = re.compile(r"[^\W\d_]+|\d+")
STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "will",
        "with",
        "de",
        "des",
        "du",
        "en",
        "et",
        "la",
        "le",
        "les",
        "un",
        "une",
        "que",
        "qui",
        "dans",
        "pour",
        "sur",
        "est",
    ]
)


def terms(text: str) -> list[str]:
    """Lower-case words. Identifiers are split on case, digits and underscores."""
    out = []
    for word in WORD.findall(SPLIT.sub(" ", text)):
        word = word.lower()
        if word in STOP or len(word) < 2:
            continue
        # A light plural rule: enough to match "names" with "name", harmless otherwise.
        out.append(word[:-1] if len(word) > 3 and word.endswith("s") and word[-2] != "s" else word)
    return out


def index(passages: list[str]) -> list[Counter]:
    """Term counts, reusable for any number of questions on the same passages."""
    return [Counter(terms(p)) for p in passages]


def scores(question: str, counts: list[Counter]) -> list[float]:
    lengths = [sum(c.values()) for c in counts]
    mean = sum(lengths) / len(lengths) or 1
    result = [0.0] * len(counts)
    for term, weight in Counter(terms(question)).items():
        having = sum(term in c for c in counts)
        if not having:
            continue
        idf = log(1 + (len(counts) - having + 0.5) / (having + 0.5))
        for i, c in enumerate(counts):
            if tf := c[term]:
                norm = K1 * (1 - B + B * lengths[i] / mean)
                result[i] += weight * idf * tf * (K1 + 1) / (tf + norm)
    return result


def fill(order, sizes, budget):
    """Take items in order, skipping those that no longer fit."""
    kept, used = [], 0
    for i in order:
        if used + sizes[i] <= budget:
            kept.append(i)
            used += sizes[i]
    return kept, used


def pack(
    question: str,
    passages: dict[str, str],
    budget_bytes: int,
    *,
    required: tuple[str, ...] = (),
    relevance: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Select passages for `question`. `required` ones are always kept, or the call is refused.

    `relevance` replaces the lexical ranking by the caller's own positive scores, such as
    embedding similarities. Measured in research/program/context_t95.py, a small embedding model
    keeps the needed passage 7 to 11 points more often: use one when it is already loaded.
    """
    if type(budget_bytes) is not int or budget_bytes < 0:
        raise ValueError("invalid_budget")
    if not passages or not set(required) <= passages.keys():
        raise ValueError("invalid_passages")
    names = list(passages)
    data = [passages[n].encode() for n in names]
    digests = [sha256(d).hexdigest() for d in data]
    sizes = [len(d) for d in data]
    first = [names.index(n) for n in dict.fromkeys(required)]
    if sum(sizes[i] for i in first) > budget_bytes:
        raise ValueError("required_passages_exceed_budget")
    counts = index(list(passages.values()))
    if relevance is None:
        rank = scores(question, counts)
    elif relevance.keys() == passages.keys():
        rank = [relevance[n] for n in names]
    else:
        raise ValueError("relevance_must_cover_every_passage")
    seen, order = {digests[i] for i in first}, list(first)
    for i in sorted(range(len(names)), key=lambda i: (-rank[i], i)):
        # Exact copies cost bytes and add nothing. Passages without any match are noise.
        if rank[i] > 0 and digests[i] not in seen:
            seen.add(digests[i])
            order.append(i)
    kept, used = fill(order, sizes, budget_bytes)
    chosen = set(kept)
    held = {t for i in kept for t in counts[i]}

    def entry(i):
        return {"id": names[i], "sha256": digests[i], "bytes": sizes[i]}

    return {
        "kept": [{**entry(i), "text": passages[names[i]]} for i in sorted(kept)],
        "omitted": [entry(i) for i in range(len(names)) if i not in chosen],
        "bytes": used,
        "source_bytes": sum(sizes),
        "missing_terms": sorted(set(terms(question)) - held),
        "ranking": "bm25" if relevance is None else "caller",
        "scope": "relevance_selection_no_guarantee_of_sufficiency",
    }
