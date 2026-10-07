import unittest
from datetime import datetime, timedelta, timezone

from ryzhuk_os.execution_plane import ExecutionPlane, ExecutionRequest, ExecutionState
from ryzhuk_os.improvement_loop import EvaluationEvidence, ImprovementLoop
from ryzhuk_os.memory_fabric import MemoryFabric, MemoryRecord
from ryzhuk_os.observability_fabric import ObservabilityFabric, TraceEvent
from ryzhuk_os.release_plane import ReleasePlane, ReleaseRequest


class Adapter:
    def execute(self, request):
        return {"ok": True, "action": request.action}


class GovernedPlaneTests(unittest.TestCase):
    def test_execution_requires_explicit_authorization(self):
        p = ExecutionPlane(authorize=lambda _: False)
        r = p.submit(ExecutionRequest("wo", "agent", "obj", "run"))
        self.assertIs(r.state, ExecutionState.BLOCKED)

    def test_execution_runs_through_adapter(self):
        p = ExecutionPlane()
        r = p.submit(ExecutionRequest("wo", "agent", "obj", "run"))
        r = p.run(r.execution_id, Adapter())
        self.assertIs(r.state, ExecutionState.SUCCEEDED)
        self.assertTrue(r.result["ok"])

    def test_memory_is_ranked_and_scoped(self):
        m = MemoryFabric()
        m.put(
            MemoryRecord(
                "m1", "task", "t", "release gate evidence", "test", confidence=0.9
            )
        )
        self.assertEqual(m.search("release", scope_id="t")[0].memory_id, "m1")

    def test_observability_correlates(self):
        o = ObservabilityFabric()
        o.emit(TraceEvent("request", "c1", "api", "start"))
        o.emit(TraceEvent("model_call", "c1", "model", "complete"))
        self.assertEqual(len(o.trace("c1")), 2)

    def test_improvement_requires_approval(self):
        i = ImprovementLoop(approve=lambda _: True)
        i.record(EvaluationEvidence("c", 0.9, "success"))
        p = i.propose("c", "increase test coverage", "high score")
        self.assertEqual(i.approve_and_apply(p.proposal_id).status, "approved")

    def test_release_blocks_without_evidence(self):
        with self.assertRaises(ValueError):
            ReleaseRequest("a", "1.0").validate()


if __name__ == "__main__":
    unittest.main()
