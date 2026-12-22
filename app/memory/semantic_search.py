"""Lightweight semantic-ish search: cosine similarity over character n-gram vectors.

No external model is needed. It matches meaning through shared word stems and
character trigrams, handles typos reasonably, and always returns real scores.
"""
from __future__ import annotations

import math
import re
from collections import Counter

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "it", "this", "that", "with", "my", "me", "i", "we", "you"}


def _stems(text: str) -> list[str]:
    words = [w for w in _WORD.findall(text.lower()) if w not in _STOP]
    stems: list[str] = []
    for w in words:
        s = w
        for suffix in ("ing", "ers", "ies", "ed", "es", "s"):
            if len(s) > len(suffix) + 2 and s.endswith(suffix):
                s = s[: -len(suffix)]
                break
        stems.append(s)
    return stems


def vectorize(text: str) -> Counter:
    vec: Counter = Counter()
    stems = _stems(text)
    for s in stems:
        vec[f"w:{s}"] += 3.0
        padded = f"^{s}$"
        for i in range(len(padded) - 2):
            vec[f"g:{padded[i:i + 3]}"] += 1.0
    return vec


def cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(value * b.get(key, 0.0) for key, value in a.items())
    if dot <= 0:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def rank(query: str, items: list[dict], text_key: str = "content", threshold: float = 0.12, limit: int = 8) -> list[tuple[dict, float]]:
    q = vectorize(query)
    scored: list[tuple[dict, float]] = []
    for item in items:
        score = cosine(q, vectorize(str(item.get(text_key, ""))))
        if score >= threshold:
            scored.append((item, score))
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored[:limit]
