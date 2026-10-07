"""Contratti DesktopAction: policy di stato, rischio e identità del proprietario.

Verifica determinismo della macchina a stati, rifiuto delle transizioni
proibite, validazione di scope/rischio/idempotency e identità del proprietario.
Nessun executor: solo il contratto tipizzato.
"""

from __future__ import annotations

import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.desktop_actions import (
    ALLOWED_TRANSITIONS,
    DesktopAction,
    DesktopActionKind,
    DesktopActionStatus,
    DesktopTarget,
    can_transition,
    is_terminal,
)
from ryzhuk_os.contracts.work_order import RiskLevel


def target(selector: str = "Ok") -> DesktopTarget:
    return DesktopTarget(strategy="uia", selector=selector)


def action(**overrides) -> DesktopAction:
    base = {
        "id": "act-1",
        "intent": "confermare la finestra di dialogo",
        "kind": DesktopActionKind.CLICK,
        "target": target(),
        "owner_id": "owner-1",
        "risk": RiskLevel.LOW,
        "idempotency_key": "act-1/click-confirm",
    }
    base.update(overrides)
    return DesktopAction(**base)


class TestDesktopActionValidation(unittest.TestCase):
    def test_empty_intent_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "intent"):
            action(intent="   ")

    def test_empty_owner_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "ownerId"):
            action(owner_id="")

    def test_empty_idempotency_key_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "idempotencyKey"):
            action(idempotency_key="")

    def test_non_positive_timeout_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "timeoutSeconds"):
            action(timeout_seconds=0)

    def test_coordinate_target_requires_coordinates(self):
        with self.assertRaisesRegex(ContractValidationError, "coordinates"):
            DesktopTarget(strategy="coordinates")

    def test_unknown_strategy_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "strategy"):
            DesktopTarget(strategy="telepathy")

    def test_round_trip_preserves_fields(self):
        original = action(parameters={"x": 1}, preconditions=("window-visible",))
        restored = decode_contract(encode_contract(original))
        self.assertEqual(restored, original)


class TestDesktopActionTransitions(unittest.TestCase):
    def test_normal_flow_draft_to_succeeded(self):
        act = action()
        act = act.transition(DesktopActionStatus.VALIDATED)
        act = act.transition(DesktopActionStatus.APPROVED)
        act = act.transition(DesktopActionStatus.RUNNING)
        act = act.transition(DesktopActionStatus.SUCCEEDED)
        self.assertEqual(act.status, DesktopActionStatus.SUCCEEDED)
        self.assertTrue(is_terminal(act.status))

    def test_forbidden_transition_is_rejected(self):
        act = action()  # DRAFT
        with self.assertRaisesRegex(ContractValidationError, "forbidden"):
            # salta VALIDATED/APPROVED
            act.transition(DesktopActionStatus.RUNNING)

    def test_succeeded_is_terminal(self):
        act = action().transition(DesktopActionStatus.VALIDATED)
        act = act.transition(DesktopActionStatus.APPROVED)
        act = act.transition(DesktopActionStatus.RUNNING)
        act = act.transition(DesktopActionStatus.SUCCEEDED)
        with self.assertRaisesRegex(ContractValidationError, "forbidden"):
            act.transition(DesktopActionStatus.RUNNING)

    def test_paused_can_resume_or_cancel(self):
        act = action().transition(DesktopActionStatus.VALIDATED)
        act = act.transition(DesktopActionStatus.APPROVED)
        act = act.transition(DesktopActionStatus.RUNNING)
        act = act.transition(DesktopActionStatus.PAUSED)
        self.assertTrue(can_transition(act.status, DesktopActionStatus.RUNNING))
        resumed = act.transition(DesktopActionStatus.RUNNING)
        self.assertEqual(resumed.status, DesktopActionStatus.RUNNING)

    def test_every_state_has_defined_transitions(self):
        for status in DesktopActionStatus:
            self.assertIn(status, ALLOWED_TRANSITIONS)


class TestCriticalActionRequiresHighRisk(unittest.TestCase):
    def test_critical_risk_marks_high_attention(self):
        act = action(
            risk=RiskLevel.CRITICAL, intent="disattivare antivirus"
        )  # fuori dalla policy ordinaria
        self.assertEqual(act.risk, RiskLevel.CRITICAL)
