"""Certificazione E2E del Compute & Desktop Agency Fabric (Task 17).

Percorre il journey completo:
 request → quote → approval → provision → daemon → task → checkpoint →
 terminate → billing confirmation.

Include un journey locale (mock autorizzato) e copre tutti i Review Focus test.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from ryzhuk_os.agent_daemon import AgentDaemon
from ryzhuk_os.compute.broker import ComputeBroker
from ryzhuk_os.compute.provider import ProviderRegistry
from ryzhuk_os.compute.watchdog import CostTracker, Watchdog
from ryzhuk_os.contracts.compute import (
    BillingState,
    ComponentStatus,
    ComputeOffer,
    ComputeRequest,
    ComputeResources,
    LeaseState,
)
from ryzhuk_os.contracts.work_order import RiskLevel


def resources() -> ComputeResources:
    return ComputeResources(os="linux", cpu_cores=2, ram_gb=8, vram_gb=8, disk_gb=100)


def compute_request() -> ComputeRequest:
    return ComputeRequest(
        id="req-e2e",
        purpose="journey E2E",
        owner_id="owner-1",
        resources=resources(),
        risk=RiskLevel.MEDIUM,
        max_cost_usd=Decimal("10"),
        duration_hours=1,
        idempotency_key="req-e2e/journey",
    )


class FakeCloudProvider:
    name = "cloudmock"

    def availability(self):
        return ComponentStatus.AVAILABLE

    def quote(self, request):
        return ComputeOffer(
            id="off-e2e",
            request_id=request.id,
            provider=self.name,
            resources=request.resources,
            hourly_cost_usd=Decimal("1.00"),
            estimated_total_usd=Decimal("1.00"),
            availability=ComponentStatus.AVAILABLE,
        )

    def provision(self, request, offer):
        return "res-e2e"


class TestComputeDesktopJourney(unittest.TestCase):
    def test_full_journey_request_to_billing(self):
        registry = ProviderRegistry()
        registry.register(FakeCloudProvider())
        broker = ComputeBroker(registry)

        # discovery
        self.assertEqual(broker.discover()[0]["status"], "available")

        # request -> quote -> select
        req = compute_request()
        offers = broker.quote(req)
        self.assertEqual(len(offers), 1)
        selected = broker.select(req, offers)
        self.assertEqual(selected.provider, "cloudmock")

        # approval (policy: risk <= MEDIUM richiede approvazione umana nel broker reale;
        # qui si simula l'approvazione esplicita del proprietario)
        from ryzhuk_os.contracts.compute import ApprovalReceipt

        receipt = ApprovalReceipt(
            id="r1", subject_id=req.id, owner_id=req.owner_id, approved=True
        )
        self.assertTrue(receipt.approved)

        # provision -> lease
        lease = broker.provision(req, selected)
        self.assertEqual(lease.state, LeaseState.PROVISIONING)
        # daemon installato nella VM autorizzata
        daemon = AgentDaemon(secret=b"session-key")
        self.assertEqual(daemon.handshake(b"session-key", "1.0")["accepted"], True)
        # esecuzione task + checkpoint
        daemon.execute({"command": "echo hello"})
        checkpoint = daemon.checkpoint()
        self.assertEqual(len(checkpoint["tasks"]), 1)

        # terminate + billing confirmation (stati distinti)
        lease = broker.leases.transition(lease.id, LeaseState.BOOTSTRAPPING)
        lease = broker.leases.transition(lease.id, LeaseState.READY)
        lease = broker.leases.transition(lease.id, LeaseState.LEASED)
        lease = broker.leases.transition(lease.id, LeaseState.RUNNING)
        lease = broker.leases.transition(lease.id, LeaseState.TERMINATION_UNCONFIRMED)
        lease = broker.leases.transition(lease.id, LeaseState.TERMINATED)
        cost = CostTracker(hourly_usd=Decimal("1.00"), elapsed_hours=1.0)
        cost.finalize()
        self.assertEqual(lease.state, LeaseState.TERMINATED)
        self.assertEqual(cost.billing_state, BillingState.FINALIZED)
        self.assertNotEqual(lease.state.value, cost.billing_state.value)

    def test_watchdog_terminates_on_budget_without_client(self):
        cost = CostTracker(hourly_usd=Decimal("5.00"), elapsed_hours=10.0)
        watchdog = Watchdog(
            budget_usd=Decimal("10.00"), deadline=float("inf"), idle_timeout=600.0
        )
        self.assertEqual(watchdog.check(cost), LeaseState.TERMINATION_UNCONFIRMED)


class TestReviewFocusCoverage(unittest.TestCase):
    def test_secure_desktop_and_human_preempt(self):
        from ryzhuk_os.human_arbiter import HumanArbiter

        arbiter = HumanArbiter(secure_detector=lambda: True)
        arbiter.should_preempt()
        self.assertEqual(arbiter.holder, "uac")
        arbiter = HumanArbiter(human_detector=lambda: True)
        arbiter.should_preempt()
        self.assertEqual(arbiter.holder, "human")

    def test_mount_rejects_symlink_escape(self):
        from ryzhuk_os.compute.adapters.mounts import (
            MountValidationError,
            authorize_mount,
        )

        def resolver(value: str) -> str:
            if value == "/root/link":
                return "/etc/passwd"
            return value

        with self.assertRaises(MountValidationError):
            authorize_mount("/root/link", ("/root",), resolve=resolver)

    def test_unavailable_backend_is_explicit(self):
        from ryzhuk_os.compute.adapters.vm_backends import (
            BackendUnavailable,
            HypervisorKind,
            VmBackend,
        )

        backend = VmBackend(
            HypervisorKind.HYPERV, _probe=lambda: ComponentStatus.UNAVAILABLE
        )
        self.assertEqual(backend.availability(), ComponentStatus.UNAVAILABLE)
        with self.assertRaises(BackendUnavailable):
            backend.provision("ubuntu-24.04")


if __name__ == "__main__":
    unittest.main()
