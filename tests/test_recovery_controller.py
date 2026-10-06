from decimal import Decimal
from types import SimpleNamespace

from ryzhuk_os.recovery_controller import RecoveryController
from ryzhuk_os.recovery_metrics import RecoveryMetrics

def test_recovery_controller_reuses_before_escalation():
    class Runtime:
        def __init__(self):
            self.calls = []
            self.metrics = RecoveryMetrics()
            self.work_orders = SimpleNamespace(get=lambda _: SimpleNamespace())
        def recovery_metric(self, _): return self.metrics
        def plan_recovery(self, *args, **kwargs):
            self.calls.append("plan")
            from ryzhuk_os.model_escalation import RecoveryPlan
            return RecoveryPlan("reuse", "continue", "usable", 20, "reuse")
        def record_reuse_attempt(self, _, plan):
            self.calls.append("reuse")
            self.metrics = self.metrics.after_reuse(plan.estimated_saved_input_tokens)
        def create_continuation_work_order(self, *_args, **_kwargs):
            self.calls.append("continuation")
            return SimpleNamespace(id="child")
        def execute(self, *_args, **_kwargs):
            self.calls.append("execute")
            return SimpleNamespace(score=0.9, proposal=SimpleNamespace(context={}, model_id="m"))
    runtime = Runtime()
    cycle = SimpleNamespace(score=0.2, proposal=SimpleNamespace(context={}, model_id="m"))
    out = RecoveryController(runtime, max_attempts=2).recover(
        "parent", cycle, lambda *_: object(),
        budget_remaining_usd=Decimal("1"),
    )
    assert out.status == "completed"
    assert runtime.calls == ["plan", "reuse", "continuation", "execute"]
    assert out.metrics.estimated_saved_input_tokens == 20
