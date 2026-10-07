"""Executor di azioni desktop e arbitro umano (Task 4).

Include i due Review Focus test richiesti dal piano:
- `test_secure_desktop_requires_human`
- `test_human_input_preempts_agent`
"""

from __future__ import annotations

import unittest
from unittest import mock

from ryzhuk_os.action_executor import DesktopActionExecutor
from ryzhuk_os.contracts.desktop_actions import (
    DesktopAction,
    DesktopActionKind,
    DesktopActionStatus,
    DesktopTarget,
)
from ryzhuk_os.contracts.work_order import RiskLevel
from ryzhuk_os.human_arbiter import HumanArbiter


def action(**overrides) -> DesktopAction:
    base = {
        "id": "act-1",
        "intent": "confermare",
        "kind": DesktopActionKind.CLICK,
        "target": DesktopTarget(strategy="uia", selector="Ok", coordinates=(10, 10)),
        "owner_id": "owner-1",
        "risk": RiskLevel.LOW,
        "idempotency_key": "act-1/click",
        "parameters": {"coordinate": [10, 10]},
    }
    base.update(overrides)
    return DesktopAction(**base)


class _AllowGate:
    """Un gate di prova che approva tutto (ON)."""

    def check(self, agent, key, detail=""):
        return None


class _DenyGate:
    def check(self, agent, key, detail=""):
        raise RuntimeError("permesso negato")


class TestSecureDesktopRequiresHuman(unittest.TestCase):
    def test_secure_desktop_requires_human(self):
        arbiter = HumanArbiter(secure_detector=lambda: True)
        executor = DesktopActionExecutor(gate=_AllowGate(), arbiter=arbiter)
        result = executor.execute(action())
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], DesktopActionStatus.PAUSED.value)
        self.assertEqual(arbiter.holder, "uac")
        self.assertIn("secure desktop", result["detail"])


class TestHumanInputPreemptsAgent(unittest.TestCase):
    def test_human_input_preempts_agent(self):
        arbiter = HumanArbiter(human_detector=lambda: True)
        executor = DesktopActionExecutor(gate=_AllowGate(), arbiter=arbiter)
        result = executor.execute(action())
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], DesktopActionStatus.PAUSED.value)
        self.assertEqual(arbiter.holder, "human")


class TestArbiter(unittest.TestCase):
    def test_resume_blocked_while_secure_desktop_active(self):
        arbiter = HumanArbiter(secure_detector=lambda: True)
        arbiter.pause_for_secure_desktop()
        arbiter.resume()
        self.assertTrue(arbiter.is_paused())

    def test_resume_allowed_when_clear(self):
        arbiter = HumanArbiter(
            human_detector=lambda: False, secure_detector=lambda: False
        )
        arbiter.pause_for_human()
        arbiter.resume()
        self.assertFalse(arbiter.is_paused())
        self.assertEqual(arbiter.holder, "agent")


class TestExecutor(unittest.TestCase):
    def test_denied_gate_returns_cancelled(self):
        executor = DesktopActionExecutor(gate=_DenyGate())
        result = executor.execute(action())
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], DesktopActionStatus.CANCELLED.value)

    def test_no_gate_is_fail_closed(self):
        executor = DesktopActionExecutor(gate=None)
        result = executor.execute(action())
        self.assertFalse(result["ok"])
        self.assertIn("policy", result["detail"])

    def test_emergency_stop_cancels(self):
        executor = DesktopActionExecutor(gate=_AllowGate())
        executor.emergency_stop()
        result = executor.execute(action())
        self.assertEqual(result["status"], DesktopActionStatus.CANCELLED.value)

    def test_success_collects_before_after_evidence(self):
        executor = DesktopActionExecutor(gate=_AllowGate())
        with mock.patch("ryzhuk_os.desktop.act", return_value={"detail": "clic fatto"}):
            result = executor.execute(action())
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], DesktopActionStatus.SUCCEEDED.value)
        self.assertIn("at", result["evidenceBefore"])
        self.assertIn("at", result["evidenceAfter"])

    def test_desktop_error_compensates(self):
        from ryzhuk_os.desktop import DesktopError

        act = action(compensation=("undo-click",))
        executor = DesktopActionExecutor(gate=_AllowGate())
        with mock.patch(
            "ryzhuk_os.desktop.act", side_effect=DesktopError("fuori schermo")
        ):
            result = executor.execute(act)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], DesktopActionStatus.FAILED.value)
        self.assertEqual(result["compensation"], ["undo-click"])

    def test_missing_coordinate_fails_with_reason(self):
        act = action(
            kind=DesktopActionKind.CLICK,
            parameters={},
            target=DesktopTarget(strategy="uia", selector="Ok", coordinates=None),
        )
        executor = DesktopActionExecutor(gate=_AllowGate())
        result = executor.execute(act)
        self.assertFalse(result["ok"])
        self.assertIn("coordinate", result["detail"])


if __name__ == "__main__":
    unittest.main()
