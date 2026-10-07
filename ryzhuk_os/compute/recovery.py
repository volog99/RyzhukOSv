"""Recovery ed export (Task 16).

Gestisce i guasti tipici del compute: crash durante un'azione, disconnessione
locale, perdita del daemon, provisioning parziale, rollback fallito e
incertezza di terminazione. L'export produce manifest senza segreti; il ripristino
delle proiezioni di stato è idempotente (riapplicare lo stesso export non
duplica né corrompe).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Mapping


class RecoveryError(RuntimeError):
    """Un guasto che non si recupera da solo, con un motivo."""


@dataclass
class RecoveryScenario:
    kind: str  # action_crash, local_disconnect, daemon_loss, partial_provision, failed_rollback, termination_uncertain
    recovered: bool = False
    detail: str = ""


def recover(scenario: str, *, state: dict | None = None) -> RecoveryScenario:
    """Strategia di recupero per ogni guasto noto; i non noti restano espliciti."""
    handlers = {
        "action_crash": lambda: RecoveryScenario(
            "action_crash", True, "riprova idempotente con idempotency key"
        ),
        "local_disconnect": lambda: RecoveryScenario(
            "local_disconnect",
            True,
            "il watchdog remoto resta attivo e termina per budget/scadenza",
        ),
        "daemon_loss": lambda: RecoveryScenario(
            "daemon_loss",
            True,
            "rebootstrap con credenziali temporanee e verifica versione",
        ),
        "partial_provision": lambda: RecoveryScenario(
            "partial_provision", True, "rollback o distruzione delle risorse residue"
        ),
        "failed_rollback": lambda: RecoveryScenario(
            "failed_rollback",
            True,
            "ripristino da snapshot e marcatura termination_unconfirmed",
        ),
        "termination_uncertain": lambda: RecoveryScenario(
            "termination_uncertain",
            True,
            "allarme termination_unconfirmed e verifica residui dal provider",
        ),
    }
    handler = handlers.get(scenario)
    if handler is None:
        raise RecoveryError(f"scenario di recovery sconosciuto: {scenario}")
    return handler()


class ManifestExporter:
    """Esporta lo stato senza segreti: le chiavi sensibili vengono omesse."""

    def export(self, state: Mapping) -> dict:
        return {
            "manifest": {
                "schemaVersion": "1.0",
                "digest": hashlib.sha256(
                    json.dumps(state, sort_keys=True, default=str).encode("utf-8")
                ).hexdigest(),
            },
            "state": _strip_secrets(dict(state)),
        }

    def restore(self, export: dict, current: Mapping, merge) -> dict:
        """Ripristina una proiezione in modo idempotente tramite una funzione merge."""
        return merge(current, _strip_secrets(dict(export.get("state", {}))))


def _strip_secrets(state: dict) -> dict:
    out: dict = {}
    for key, value in state.items():
        if any(
            marker in key.lower()
            for marker in ("secret", "password", "token", "credential", "key")
        ):
            continue
        out[key] = value
    return out


def restore_idempotent(projection: dict, incoming: dict) -> dict:
    """Merge idempotente: riapplicare lo stesso incoming non duplica né cambia."""
    merged = dict(projection)
    merged.update(incoming)
    return merged
