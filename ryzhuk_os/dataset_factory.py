"""La Training Data Factory: da record verificati a dataset riproducibili.

Pipeline essenziale e deterministica: si prendono solo i record `training_eligible`
(quarantena, revoca e scadenza già esclusi dallo store), si deduplica per hash del
testo, si separa train/validation/test senza contaminazione e si produce un
`DatasetManifest` con hash e provenienza. L'evaluation set è immutabile: il test
non entra mai nel training.
"""

from __future__ import annotations

import hashlib

from ryzhuk_os.contracts.model_management import DatasetManifest
from ryzhuk_os.experience import ExperienceStore


def digest(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def deduplicate(records, key=None) -> tuple:
    """Elimina i record con la stessa chiave (default: hash del testo)."""
    key = key or (lambda r: digest(r.text))
    seen: set[str] = set()
    out = []
    for record in records:
        marker = key(record)
        if marker in seen:
            continue
        seen.add(marker)
        out.append(record)
    return tuple(out)


def split(
    records, train: float = 0.8, validation: float = 0.1
) -> tuple[tuple, tuple, tuple]:
    """Uno split deterministico e senza sovrapposizioni, ordinato per id."""
    ordered = sorted(records, key=lambda r: r.id)
    total = len(ordered)
    train_n = int(total * train)
    val_n = int(total * validation)
    return (
        tuple(ordered[:train_n]),
        tuple(ordered[train_n : train_n + val_n]),
        tuple(ordered[train_n + val_n :]),
    )


class DatasetFactory:
    def __init__(self, store: ExperienceStore) -> None:
        self.store = store

    def build(
        self, category: str = "", train: float = 0.8, validation: float = 0.1
    ) -> DatasetManifest:
        eligible = self.store.eligible_records(category)
        unique = deduplicate(eligible)
        train_set, validation_set, test_set = split(unique, train, validation)
        manifest = DatasetManifest(
            id="dataset-" + (digest(category) if category else "all"),
            splits={
                "train": len(train_set),
                "validation": len(validation_set),
                "test": len(test_set),
            },
            sources=tuple(r.id for r in unique),
            hash=digest("".join(r.text for r in unique)),
            provenance=tuple(r.id for r in unique),
        )
        self._last = (train_set, validation_set, test_set)
        return manifest

    def last_split(self) -> tuple[tuple, tuple, tuple]:
        return self._last if hasattr(self, "_last") else ((), (), ())
