"""I controlli di sicurezza (§11) collegati allo stato autorevole.

Il kill switch deve sopravvivere ai riavvii: se il processo si riavvia e il kill
sparisce, non e' un kill switch. Qui lo stato vive come contratto versionato e
il DLP resta un controllo senza memoria (si calcola sul payload di turno).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ryzhuk_os.contracts.common import ContractValidationError, utc_now
from ryzhuk_os.contracts.security import KillSwitchState
from ryzhuk_os.security_controls import dlp, requires_confirmation

STATE_TYPE = KillSwitchState.CONTRACT_TYPE
STATE_ID = "kill-switch"


class SecurityState:
    """Kill switch persistente + DLP, sopra lo stato autorevole."""

    def __init__(self, contracts: Any, kill_switch: Any = None) -> None:
        self._contracts = contracts
        self._kill = kill_switch or _new_kill_switch()

    def state(self) -> KillSwitchState:
        saved = self._contracts.get(STATE_TYPE, STATE_ID)
        if isinstance(saved, KillSwitchState):
            return saved
        return KillSwitchState(id=STATE_ID)

    def _save(self, active: tuple[tuple[str, str], ...]) -> KillSwitchState:
        current = self.state()
        record = replace(current, active=active, updated_at=utc_now())
        self._contracts.save(record, expected_revision=current.revision)
        saved = self._contracts.get(STATE_TYPE, STATE_ID)
        if not isinstance(saved, KillSwitchState):
            raise ContractValidationError("stato del kill switch non salvato")
        return saved

    def pull(self, scope: str, target: str = "*") -> KillSwitchState:
        """Tira il freno: fail-closed, e resta tirato anche dopo un riavvio."""
        self._refresh()
        self._kill.pull(scope, target)
        return self._save(tuple(sorted(self._kill.active())))

    def release(self, scope: str, target: str = "*") -> KillSwitchState:
        self._refresh()
        self._kill.release(scope, target)
        return self._save(tuple(sorted(self._kill.active())))

    def is_killed(self, scope: str, target: str = "*") -> bool:
        self._refresh()
        return self._kill.is_killed(scope, target)

    def active(self) -> list[dict]:
        self._refresh()
        return [
            {"scope": scope, "target": target} for scope, target in self._kill.active()
        ]

    def load(self) -> KillSwitchState:
        """Riallinea il kill switch in memoria con lo stato salvato."""
        self._refresh()
        return self.state()

    def _refresh(self) -> None:
        """Lo stato salvato e' l'unico autorevole: si rilegge prima di decidere."""
        state = self.state()
        self._kill = _new_kill_switch()
        for scope, target in state.active:
            self._kill.pull(scope, target)

    def scopes(self) -> tuple[str, ...]:
        return tuple(self._kill.SCOPES)

    def check_payload(self, payload: dict, secrets: dict | None = None) -> dict:
        """Cosa impedisce a questo payload di uscire dal perimetro."""
        reasons = list(dlp(payload or {}, secrets or {}))
        return {"blocked": bool(reasons), "reasons": reasons}


def _new_kill_switch() -> Any:
    from ryzhuk_os.security_controls import KillSwitch

    return KillSwitch()


def sensitive_actions() -> tuple[str, ...]:
    from ryzhuk_os.security_controls import SENSITIVE_ACTIONS

    return tuple(SENSITIVE_ACTIONS)


def fundamental_actions() -> tuple[str, ...]:
    from ryzhuk_os.security_controls import FUNDAMENTAL_ACTIONS

    return tuple(FUNDAMENTAL_ACTIONS)


def needs_confirmation(action: str) -> bool:
    return requires_confirmation(action)
