"""Contaminazione semantica e golden evaluation set immutabile (Training Data Factory).

Un record derivato da un benchmark (o semanticamente simile a un esempio
golden) eredita il divieto di training. La similarità usa un'approssimazione
stabile basata su token (senza dipendere da embedding esterni): è dichiarata
come euristica, non come verità semantica garantita.
"""

from __future__ import annotations

import re


def tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-zà-ù0-9]+", (text or "").lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class GoldenEvaluationSet:
    """Un set immutabile che non entra mai nel training."""

    def __init__(self, examples: list[str]) -> None:
        self._examples = list(examples)

    def examples(self) -> tuple[str, ...]:
        return tuple(self._examples)

    def excludes(self, record_text: str, threshold: float = 0.75) -> bool:
        """True se il record è semanticamente troppo vicino a un esempio golden."""
        return any(
            jaccard(record_text, example) >= threshold for example in self._examples
        )

    def filter_training(
        self, records: list, threshold: float = 0.75
    ) -> tuple[list, list]:
        """Restituisce (ammessi al training, esclusi per contaminazione)."""
        allowed = []
        excluded = []
        for record in records:
            text = getattr(record, "text", record if isinstance(record, str) else "")
            if self.excludes(text, threshold):
                excluded.append(record)
            else:
                allowed.append(record)
        return allowed, excluded
