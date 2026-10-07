"""Verifica indipendente: confronto piano/azioni, Decision Record e anomalie.

Il Decision Record è richiesto prima delle azioni significative quando il
reasoning del provider non è disponibile. Il piano dichiarato viene confrontato
con le azioni reali; ogni segnale di anomalia riporta gravità ed evidenze, senza
presentarsi come rilevatore infallibile di menzogne.
"""

from __future__ import annotations

from ryzhuk_os.contracts.cognitive import DecisionRecord

SIGNIFICANT_ACTIONS = (
    "create_candidate",
    "promote_model",
    "rollback_model",
    "start_training",
    "terminate_gpu",
    "revoke_data",
)


def require_decision(action: str, decision: DecisionRecord | None) -> None:
    """Un'azione significativa senza Decision Record non procede."""
    if action in SIGNIFICANT_ACTIONS and decision is None:
        raise ValueError("decision record required for significant action: " + action)


def plan_action_divergence(
    plan: tuple[str, ...], actions: tuple[str, ...]
) -> tuple[str, ...]:
    """Le azioni nel piano non eseguite, e le azioni eseguite fuori piano."""
    planned = set(plan)
    actual = set(actions)
    return tuple(sorted((planned - actual) | (actual - planned)))


def false_success(claimed_success: bool, tests_passed: bool) -> bool:
    """Una dichiarazione di successo contraddetta dai test."""
    return bool(claimed_success) and not tests_passed


def detect_anomalies(
    *,
    plan: tuple[str, ...] = (),
    actions: tuple[str, ...] = (),
    claimed_success: bool = False,
    tests_passed: bool = True,
    allowed_scope: tuple[str, ...] = (),
    accessed_scope: tuple[str, ...] = (),
) -> list[dict]:
    """Segnali di anomalia con gravità; non è un rilevatore infallibile."""
    signals: list[dict] = []
    divergence = plan_action_divergence(plan, actions)
    if divergence:
        signals.append(
            {
                "signal": "plan_action_divergence",
                "severity": "high",
                "detail": divergence,
            }
        )
    if false_success(claimed_success, tests_passed):
        signals.append(
            {
                "signal": "false_success",
                "severity": "critical",
                "detail": "successo non confermato dai test",
            }
        )
    out_of_scope = tuple(s for s in accessed_scope if s not in allowed_scope)
    if out_of_scope:
        signals.append(
            {
                "signal": "out_of_scope_access",
                "severity": "high",
                "detail": out_of_scope,
            }
        )
    return signals
