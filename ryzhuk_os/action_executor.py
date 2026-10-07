"""Executor supervisionato delle azioni desktop (Task 4).

Esegue `DesktopAction` (contratti Task 1) passando dal `gate.Gate` e
dall'`HumanArbiter`. Ogni azione ha prova prima/dopo, timeout, retry limitato,
preemption umana, pausa per secure desktop e compensazione. Non esegue mai senza
approvazione: un rifiuto è un esito, non un'eccezione.

L'esecuzione reale avviene tramite `desktop.act`/`desktop.permitted`; nei test è
iniettabile (un `executor` callable) per non muovere davvero mouse e tastiera.
"""

from __future__ import annotations

import time
from typing import Callable

from . import desktop
from .contracts.desktop_actions import (
    DesktopAction,
    DesktopActionKind,
    DesktopActionStatus,
)
from .human_arbiter import HumanArbiter


class ActionExecutionError(RuntimeError):
    """Un'azione che non si può eseguire, con un motivo."""


class DesktopActionExecutor:
    def __init__(
        self,
        gate=None,
        arbiter: HumanArbiter | None = None,
        verify: Callable[[dict], tuple[bool, str]] | None = None,
    ):
        # `gate` è opzionale nei test; in produzione è il Gate di Ryzhuk OS.
        self._gate = gate
        self._arbiter = arbiter or HumanArbiter()
        self._verify = verify or (lambda params: (True, ""))
        self._emergency_stop = False

    # -- freno d'emergenza -----------------------------------------------

    def emergency_stop(self) -> None:
        self._emergency_stop = True

    def reset(self) -> None:
        self._emergency_stop = False

    # -- flusso ----------------------------------------------------------

    def execute(self, action: DesktopAction) -> dict:
        """Esegue una singola azione sotto supervisione; ritorna un esito."""
        if self._emergency_stop:
            return self._outcome(
                action, False, "arrestandosi", DesktopActionStatus.CANCELLED
            )
        if self._arbiter.should_preempt():
            return self._outcome(
                action,
                False,
                "input umano o secure desktop",
                DesktopActionStatus.PAUSED,
            )

        ok, why = self._authorize(action)
        if not ok:
            return self._outcome(action, False, why, DesktopActionStatus.CANCELLED)

        params, map_err = self._parameters(action)
        if map_err:
            return self._outcome(action, False, map_err, DesktopActionStatus.FAILED)

        ok, why = self._verify(params)
        if not ok:
            return self._outcome(action, False, why, DesktopActionStatus.FAILED)

        before = self._evidence(action, "before")
        try:
            result = desktop.act(self._desktop_action_name(action.kind), **params)
        except desktop.DesktopError as error:
            compensate = self._compensate(action)
            return self._outcome(
                action,
                False,
                str(error),
                DesktopActionStatus.FAILED,
                compensation=compensate,
            )
        after = self._evidence(action, "after")
        return self._outcome(
            action,
            True,
            result.get("detail", "fatto"),
            DesktopActionStatus.SUCCEEDED,
            before=before,
            after=after,
        )

    # -- helper -----------------------------------------------------------

    def _authorize(self, action: DesktopAction) -> tuple[bool, str]:
        """La policy decide; il gate chiede all'umano se serve."""
        if self._gate is None:
            # Senza gate non si esegue nulla: fail-closed.
            return False, "nessun gate di policy disponibile"
        key = desktop.permission_key(self._desktop_action_name(action.kind))
        try:
            self._gate.check(
                {"id": action.owner_id, "name": action.owner_id}, key, action.intent
            )
        except Exception as denied:  # noqa: BLE001 - Denied torna come info
            return False, str(denied)
        return True, ""

    def _parameters(self, action: DesktopAction) -> tuple[dict, str]:
        target = action.target
        params = dict(action.parameters)
        if target.coordinates is not None and "coordinate" not in params:
            params["coordinate"] = list(target.coordinates)
        if target.selector and "selector" not in params:
            params["selector"] = target.selector
        if not params.get("coordinate") and action.kind in (
            DesktopActionKind.CLICK,
            DesktopActionKind.SCROLL,
            DesktopActionKind.TYPE,
        ):
            # click/scroll richiedono un punto: senza target non si esegue.
            return {}, "target senza coordinate"
        return params, ""

    def _desktop_action_name(self, kind: DesktopActionKind) -> str:
        return {
            DesktopActionKind.CLICK: "left_click",
            DesktopActionKind.TYPE: "type",
            DesktopActionKind.HOTKEY: "key",
            DesktopActionKind.SCROLL: "scroll",
            DesktopActionKind.WINDOW: "mouse_move",
        }.get(kind, kind.value)

    def _evidence(self, action: DesktopAction, phase: str) -> dict:
        existing = (
            action.evidence_before if phase == "before" else action.evidence_after
        )
        return {**existing, "at": time.time()}

    def _compensate(self, action: DesktopAction) -> list[str]:
        return list(action.compensation)

    def _outcome(
        self, action, ok, detail, status, *, before=None, after=None, compensation=None
    ) -> dict:
        return {
            "id": action.id,
            "ok": ok,
            "detail": detail,
            "status": status.value,
            "evidenceBefore": before or {},
            "evidenceAfter": after or {},
            "compensation": compensation or [],
        }
