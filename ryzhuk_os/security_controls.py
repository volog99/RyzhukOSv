"""Controlli di sicurezza: kill switch, conferme, DLP e autorizzazione fail-closed.

La sezione 11 chiede fail-closed, separazione dei ruoli, conferma umana per le
azioni sensibili, DLP prima dell invio e kill switch a piu livelli. Qui ci sono i
meccanismi deterministici; la redazione dei dati personali e gia in guardrails.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from hashlib import sha256

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.security import PolicyDecision, PolicyOutcome
from ryzhuk_os.guardrails import blocked, leaked_secrets

SENSITIVE_ACTIONS = (
    "deploy-production",
    "payment",
    "domain-change",
    "delete-customer-data",
    "escalate-permissions",
)

FUNDAMENTAL_ACTIONS = (
    "modify-policy",
    "change-verifier",
    "disable-ledger",
    "disable-audit-trail",
    "raise-autonomy",
    "disable-kill-switch",
)


class KillSwitch:
    """Kill switch per scope: global, project, agent, provider, tool.

    Fail-closed: il kill globale spegne tutto; un kill di scope spegne l intero
    scope oppure il singolo bersaglio.
    """

    SCOPES = ("global", "project", "agent", "provider", "tool")

    def __init__(self) -> None:
        self._killed: set[tuple[str, str]] = set()

    def pull(self, scope: str, target: str = "*") -> None:
        if scope not in self.SCOPES:
            raise ContractValidationError("unknown kill switch scope: " + str(scope))
        if not (target or "").strip():
            raise ContractValidationError("a kill switch target must not be empty")
        self._killed.add((scope, target))

    def release(self, scope: str, target: str = "*") -> None:
        self._killed.discard((scope, target))

    def is_killed(self, scope: str, target: str = "*") -> bool:
        if ("global", "*") in self._killed:
            return True
        return (scope, "*") in self._killed or (scope, target) in self._killed

    def active(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(self._killed))


def requires_confirmation(action: str) -> bool:
    """Deploy, pagamenti, domini, cancellazioni e privilegi vogliono un essere umano."""
    return action in SENSITIVE_ACTIONS


def is_governor_prohibited(action: str) -> bool:
    """Il Governor non puo cambiare policy fondamentali, verifier, ledger o autonomia."""
    return action in FUNDAMENTAL_ACTIONS


class ApprovalGate:
    """Conferme umane registrate per le azioni sensibili."""

    def __init__(self) -> None:
        self._approved: set[tuple[str, str]] = set()

    def approve(self, action: str, subject: str) -> None:
        if not requires_confirmation(action):
            raise ContractValidationError("this action does not require confirmation")
        if not subject.strip():
            raise ContractValidationError("an approval needs a subject")
        self._approved.add((action, subject))

    def is_approved(self, action: str, subject: str) -> bool:
        return (action, subject) in self._approved


def dlp(payload: Mapping[str, object], secrets: Mapping[str, str]) -> tuple[str, ...]:
    """Le ragioni per cui un payload non deve lasciare il perimetro (invio o export)."""
    reasons = list(leaked_secrets(payload, secrets))
    text = json.dumps(payload, ensure_ascii=False, default=str)
    reasons.extend("contenuto bloccato: " + why for why in blocked(text))
    return tuple(reasons)


def fail_closed_authorize(
    *,
    subject: str,
    action: str,
    resource: str,
    correlation_id: str,
    allowlist: Sequence[str] = (),
    policy_version: str = "1.0",
    decision_id: str = "",
) -> PolicyDecision:
    """Politica fail-closed: si consente solo cio che e esplicitamente allowlistato."""
    allowed = action in set(allowlist)
    decision_id = decision_id or (
        "dec-"
        + sha256(
            (subject + "|" + action + "|" + resource + "|" + correlation_id).encode(
                "utf-8"
            )
        ).hexdigest()[:24]
    )
    return PolicyDecision(
        id=decision_id,
        subject=subject,
        action=action,
        resource=resource,
        context={"allowlist": list(allowlist)},
        policy_version=policy_version,
        outcome=PolicyOutcome.ALLOW if allowed else PolicyOutcome.DENY,
        reason="allowlisted" if allowed else "deny by default (fail-closed)",
        obligations=(),
        correlation_id=correlation_id,
    )
