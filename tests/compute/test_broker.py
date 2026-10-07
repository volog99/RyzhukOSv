"""Compute Broker core (Task 7).

Verifica discovery/quote/select/approve/provision/status, la macchina a stati
del lease, l'idempotenza e che un backend indisponibile non restituisca mai un
finto successo.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from ryzhuk_os.compute.broker import BrokerError, ComputeBroker
from ryzhuk_os.compute.lease_manager import LeaseManager
from ryzhuk_os.compute.provider import ProviderRegistry
from ryzhuk_os.contracts.compute import (
    ComponentStatus,
    ComputeLease,
    ComputeOffer,
    ComputeRequest,
    ComputeResources,
    LeaseState,
)
from ryzhuk_os.contracts.work_order import RiskLevel


def resources() -> ComputeResources:
    return ComputeResources(os="linux", cpu_cores=2, ram_gb=8, vram_gb=4, disk_gb=50)


def request(max_cost="10", **overrides) -> ComputeRequest:
    base = {
        "id": "req-1",
        "purpose": "inferenza",
        "owner_id": "owner-1",
        "resources": resources(),
        "risk": RiskLevel.MEDIUM,
        "max_cost_usd": Decimal(max_cost),
        "duration_hours": 1,
        "idempotency_key": "req-1/x",
    }
    base.update(overrides)
    return ComputeRequest(**base)


class FakeProvider:
    def __init__(
        self,
        name,
        status=ComponentStatus.AVAILABLE,
        hourly="1.00",
        provision_id="res-1",
    ):
        self.name = name
        self._status = status
        self._hourly = hourly
        self._provision_id = provision_id

    def availability(self):
        return self._status

    def quote(self, request):
        hourly = Decimal(self._hourly)
        return ComputeOffer(
            id=f"off-{self.name}",
            request_id=request.id,
            provider=self.name,
            resources=request.resources,
            hourly_cost_usd=hourly,
            estimated_total_usd=hourly * Decimal(str(request.duration_hours)),
            availability=self._status,
        )

    def provision(self, request, offer):
        return self._provision_id


class TestBrokerDiscovery(unittest.TestCase):
    def test_discover_reports_real_status(self):
        registry = ProviderRegistry()
        registry.register(FakeProvider("aws", status=ComponentStatus.AVAILABLE))
        registry.register(FakeProvider("proxmox", status=ComponentStatus.UNAVAILABLE))
        broker = ComputeBroker(registry)
        statuses = {row["name"]: row["status"] for row in broker.discover()}
        self.assertEqual(statuses["aws"], "available")
        self.assertEqual(statuses["proxmox"], "unavailable")


class TestQuoteAndSelect(unittest.TestCase):
    def test_unavailable_provider_never_quotes(self):
        registry = ProviderRegistry()
        registry.register(FakeProvider("proxmox", status=ComponentStatus.UNAVAILABLE))
        broker = ComputeBroker(registry)
        self.assertEqual(broker.quote(request()), [])

    def test_selects_cheapest_within_budget(self):
        registry = ProviderRegistry()
        registry.register(FakeProvider("aws", hourly="1.00"))
        registry.register(FakeProvider("gcp", hourly="0.50"))
        broker = ComputeBroker(registry)
        offers = broker.quote(request())
        selected = broker.select(request(), offers)
        self.assertEqual(selected.provider, "gcp")

    def test_select_fails_when_over_budget(self):
        registry = ProviderRegistry()
        registry.register(FakeProvider("aws", hourly="100.00"))
        broker = ComputeBroker(registry)
        offers = broker.quote(request(max_cost="10"))
        with self.assertRaises(BrokerError):
            broker.select(request(max_cost="10"), offers)


class TestProvisionAndLease(unittest.TestCase):
    def test_provision_returns_a_provisioning_lease(self):
        registry = ProviderRegistry()
        registry.register(FakeProvider("aws"))
        broker = ComputeBroker(registry)
        offer = broker.quote(request())[0]
        lease = broker.provision(request(), offer)
        self.assertEqual(lease.state, LeaseState.PROVISIONING)
        self.assertEqual(lease.provider, "aws")

    def test_status_unknown_lease_raises(self):
        broker = ComputeBroker(ProviderRegistry())
        with self.assertRaises(BrokerError):
            broker.status("nope")


class TestLeaseStateMachineIdempotency(unittest.TestCase):
    def test_repeat_transition_is_idempotent(self):
        manager = LeaseManager()
        lease = _lease(LeaseState.QUOTED)
        manager.put(lease)
        a = manager.transition("l-1", LeaseState.APPROVED)
        b = manager.transition("l-1", LeaseState.APPROVED)
        self.assertIs(a, b)

    def test_forbidden_transition_raises(self):
        from ryzhuk_os.contracts.common import ContractValidationError

        manager = LeaseManager()
        manager.put(_lease(LeaseState.QUOTED))
        with self.assertRaises(ContractValidationError):
            manager.transition("l-1", LeaseState.RUNNING)


def _lease(state: LeaseState) -> ComputeLease:
    return ComputeLease(
        id="l-1",
        request_id="req-1",
        offer_id="off-aws",
        provider="aws",
        owner_id="owner-1",
        budget_usd=Decimal("10"),
        expires_at="duration-1h",
        allowed_operations=("stop", "suspend"),
        state=state,
    )


if __name__ == "__main__":
    unittest.main()
