from decimal import Decimal
from types import SimpleNamespace

from ryzhuk_os.model_escalation import RecoveryPlan
from ryzhuk_os.recovery_controller import RecoveryController
from ryzhuk_os.recovery_metrics import RecoveryMetrics


def _cycle(score, model, *, verified=False):
    # Same shape as AgentCycle: status, result and stages are read by the controller.
    return SimpleNamespace(
        status="succeeded",
        score=score,
        result={"verified": True} if verified else {},
        stages=[],
        proposal=SimpleNamespace(context={}, model_id=model, risk_level="low"),
    )


def test_recovery_controller_reuses_before_escalation():
    class Runtime:
        def __init__(self):
            self.calls = []
            self.metrics = RecoveryMetrics()
            self.work_orders = SimpleNamespace(get=lambda _: SimpleNamespace())

        def recovery_metric(self, _):
            return self.metrics

        def plan_recovery(self, *args, **kwargs):
            self.calls.append("plan")
            return RecoveryPlan("reuse", "continue", "usable", 20, "reuse")

        def record_reuse_attempt(self, _, plan, *, base_metrics=None):
            self.calls.append("reuse")
            self.metrics = (base_metrics or self.metrics).after_reuse(
                plan.estimated_saved_input_tokens
            )
            return self.metrics

        def create_continuation_work_order(self, *_args, **_kwargs):
            self.calls.append("continuation")
            return SimpleNamespace(id="child")

        def execute(self, *_args, **_kwargs):
            self.calls.append("execute")
            return _cycle(0.9, "m", verified=True)

        def provider_for_model(self, _):
            return "provider"

    runtime = Runtime()
    cycle = _cycle(0.2, "m")
    out = RecoveryController(runtime, max_attempts=3).recover(
        "parent",
        cycle,
        lambda *_: object(),
        budget_remaining_usd=Decimal("1"),
    )
    assert out.status == "completed"
    assert runtime.calls == ["plan", "reuse", "continuation", "execute"]
    assert out.metrics.estimated_saved_input_tokens == 20
    assert out.metrics.reuse_attempts == 1


def test_recovery_controller_escalates_after_one_insufficient_reuse():
    class Runtime:
        def __init__(self):
            self.metrics = RecoveryMetrics()
            self.work_orders = SimpleNamespace(get=lambda item: SimpleNamespace(id=item))
            self.calls = []

        def recovery_metric(self, _):
            return self.metrics

        def plan_recovery(self, *args, **kwargs):
            self.calls.append("plan")
            return RecoveryPlan("reuse", "continue", "usable", 20, "reuse")

        def record_reuse_attempt(self, _, plan, *, base_metrics=None):
            self.calls.append("reuse")
            self.metrics = (base_metrics or self.metrics).after_reuse(
                plan.estimated_saved_input_tokens
            )
            return self.metrics

        def create_continuation_work_order(self, *_args, **_kwargs):
            self.calls.append("continuation")
            return SimpleNamespace(id="child")

        def provider_for_model(self, _):
            return "provider-a"

        def route_escalation(self, order, **kwargs):
            self.calls.append(("escalate", kwargs["current_provider"]))
            return SimpleNamespace(allowed=True, estimated_cost_usd=Decimal("0.12"))

        def record_escalation_attempt(self, _, cost, *, base_metrics=None):
            self.calls.append("record-escalation")
            self.metrics = (base_metrics or self.metrics).after_escalation(float(cost))
            return self.metrics

        def execute(self, work_order_id, adapter):
            self.calls.append(("execute", work_order_id))
            # The first continuation is insufficient, the escalated run passes.
            first = sum(
                1 for call in self.calls if isinstance(call, tuple) and call[0] == "execute"
            )
            return _cycle(0.4 if first == 1 else 0.95, "m2", verified=True)

    runtime = Runtime()
    cycle = _cycle(0.2, "m1")
    out = RecoveryController(runtime, max_attempts=2).recover(
        "parent",
        cycle,
        lambda *_: object(),
        budget_remaining_usd=Decimal("1"),
    )
    assert out.status == "completed"
    assert out.metrics.attempts == 2
    assert out.metrics.reuse_attempts == 1
    assert out.metrics.escalation_attempts == 1
    assert out.metrics.estimated_saved_input_tokens == 20
    assert out.metrics.actual_cost_usd == 0.12
    assert runtime.calls == [
        "plan",
        "reuse",
        "continuation",
        ("execute", "child"),
        ("escalate", "provider-a"),
        "record-escalation",
        ("execute", "child"),
    ]
