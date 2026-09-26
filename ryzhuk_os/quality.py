"""Scoring qualità, deduplicazione e controlli anti-poisoning (Task D7).

Il punteggio combina provenienza, verifica, pertinenza, completezza, novità,
autorizzazione e risultato. I duplicati esatti e i frammenti vengono rilevati; i
record avvelenati (segreti, licenza incerta, contraddizioni, fonte contaminata)
vanno in quarantena.
"""

from __future__ import annotations

from collections import Counter

from ryzhuk_os.dataset_factory import digest

WEIGHTS = {
    "provenance": 0.15,
    "verification": 0.20,
    "relevance": 0.20,
    "completeness": 0.15,
    "novelty": 0.10,
    "authorization": 0.10,
    "outcome": 0.10,
}


def score_record(factors: dict) -> float:
    total = sum(WEIGHTS.get(key, 0.0) * float(factors.get(key, 0.0)) for key in WEIGHTS)
    return round(min(1.0, max(0.0, total)), 4)


def exact_duplicate_hashes(texts: list[str]) -> set[str]:
    counts = Counter(digest(t) for t in texts)
    return {h for h, count in counts.items() if count > 1}


def is_fragment(a: str, b: str) -> bool:
    return a != b and (a in b or b in a)


def is_poisoned(
    *,
    secret: bool = False,
    license_uncertain: bool = False,
    contradictory: bool = False,
    contaminated_source: bool = False,
) -> bool:
    return secret or license_uncertain or contradictory or contaminated_source
