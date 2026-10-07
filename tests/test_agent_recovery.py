from ryzhuk_os.agent_recovery import AgentRecovery


class L:
    def sweep(self, *, now):
        return ("a1",)


class W:
    def stale_items(self, timeout):
        return [type("I", (), {"id": "q1", "work_order_id": "w1"})()]

    def requeue(self, item_id):
        self.requeued = item_id

    def latest_checkpoint(self, work_order_id):
        return object()


def test_recovery_reports_stale_work():
    w = W()
    r = AgentRecovery(L(), w).recover(now=100, queue_timeout=10)
    assert r.offline_agents == ("a1",)
    assert r.stale_queue_items == ("q1",)
    assert r.restored_work_orders == ("w1",)
    assert w.requeued == "q1"
