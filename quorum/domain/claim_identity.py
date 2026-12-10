"""Natural identity of a claim within one analysis run (QA D3).

Two rows with the same agent, stance and text (case and whitespace ignored) are
the same claim. Persistence skips a key that is already stored for the run, and
reads collapse duplicate rows written before that fix, so every surface counts
the same set of claims.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

ClaimKey = tuple[str, str, str]


def claim_key(agent: str, text: str, stance: str) -> ClaimKey:
    return (
        (agent or "").strip().lower(),
        " ".join((text or "").split()).lower(),
        (stance or "").strip().lower(),
    )


def unique_by_claim_key[T](items: Iterable[T], key: Callable[[T], ClaimKey]) -> list[T]:
    """Keep the first item for each claim key, preserving order."""
    seen: set[ClaimKey] = set()
    result: list[T] = []
    for item in items:
        k = key(item)
        if k in seen:
            continue
        seen.add(k)
        result.append(item)
    return result
