"""Contratti Compute: request, offer, lease, rischio e approval receipt.

Copre la macchina a stati del lease (spec 01B, tutti gli stati), i costi non
negativi, l'idempotency, l'identità dell'owner, le transizioni proibite e il
round-trip dei contratti registerati.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.compute import (
    ApprovalReceipt,
    BillingState,
    ComponentStatus,
    ComputeLease,
    ComputeOffer,
    ComputeRequest,
    ComputeResources,
    LeaseState,
    RiskDecision,
    can_transition_lease,
    is_terminal_lease,
)
from ryzhuk_os.contracts.work_order import RiskLevel


def resources() -> ComputeResources:
    return ComputeResources(os="linux", cpu_cores=4, ram_gb=16, vram_gb=8, disk_gb=100)


def request(**overrides) -> ComputeRequest:
    base = {
        "id": "req-1",
        "purpose": "training LoRA",
        "owner_id": "owner-1",
        "resources": resources(),
        "risk": RiskLevel.MEDIUM,
        "max_cost_usd": Decimal("20"),
        "duration_hours": 2,
        "idempotency_key": "req-1/training",
    }
    base.update(overrides)
    return ComputeRequest(**base)


def offer() -> ComputeOffer:
    return ComputeOffer(
        id="off-1",
        request_id="req-1",
        provider="aws",
        resources=resources(),
        hourly_cost_usd=Decimal("1.20"),
        estimated_total_usd=Decimal("2.40"),
    )


def lease(**overrides) -> ComputeLease:
    base = {
        "id": "lease-1",
        "request_id": "req-1",
        "offer_id": "off-1",
        "provider": "aws",
        "owner_id": "owner-1",
        "budget_usd": Decimal("20"),
        "expires_at": "2026-09-24T20:00:00Z",
        "allowed_operations": ("stop", "suspend", "snapshot"),
        "state": LeaseState.DRAFT,
    }
    base.update(overrides)
    return ComputeLease(**base)


class TestComputeRequestValidation(unittest.TestCase):
    def test_empty_purpose_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "purpose"):
            request(purpose="")

    def test_empty_owner_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "ownerId"):
            request(owner_id="")

    def test_empty_idempotency_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "idempotencyKey"):
            request(idempotency_key="")

    def test_negative_cost_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "maxCostUsd"):
            request(max_cost_usd=Decimal("-1"))

    def test_negative_resources_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "ram_gb"):
            ComputeResources(os="linux", ram_gb=-4)

    def test_round_trip(self):
        original = request()
        self.assertEqual(decode_contract(encode_contract(original)), original)


class TestComputeOffer(unittest.TestCase):
    def test_negative_costs_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "cost"):
            ComputeOffer(
                id="o",
                request_id="r",
                provider="p",
                resources=resources(),
                hourly_cost_usd=Decimal("-0.01"),
                estimated_total_usd=Decimal("0"),
            )

    def test_round_trip(self):
        original = offer()
        self.assertEqual(decode_contract(encode_contract(original)), original)


class TestLeaseStateMachine(unittest.TestCase):
    def test_happy_path_to_running(self):
        lease_ = lease()
        for target in (
            LeaseState.QUOTED,
            LeaseState.APPROVED,
            LeaseState.PROVISIONING,
            LeaseState.BOOTSTRAPPING,
            LeaseState.READY,
            LeaseState.LEASED,
            LeaseState.RUNNING,
        ):
            lease_ = lease_.transition(target)
        self.assertEqual(lease_.state, LeaseState.RUNNING)

    def test_forbidden_jump_rejected(self):
        lease_ = lease()  # DRAFT
        with self.assertRaisesRegex(ContractValidationError, "forbidden lease"):
            lease_.transition(LeaseState.RUNNING)

    def test_stop_suspend_terminate_are_distinct(self):
        running = lease(state=LeaseState.RUNNING)
        # terminate diretto è proibito: deve passare da termination_unconfirmed
        with self.assertRaisesRegex(ContractValidationError, "forbidden"):
            running.transition(LeaseState.TERMINATED)
        # suspend è una transizione legale e distinta da terminate
        suspended = running.transition(LeaseState.SUSPENDED)
        self.assertEqual(suspended.state, LeaseState.SUSPENDED)

    def test_termination_unconfirmed_is_not_terminal(self):
        lease_ = lease(state=LeaseState.RUNNING)
        unconfirmed = lease_.transition(LeaseState.TERMINATION_UNCONFIRMED)
        self.assertFalse(is_terminal_lease(unconfirmed.state))
        done = unconfirmed.transition(LeaseState.TERMINATED)
        self.assertTrue(is_terminal_lease(done.state))

    def test_billing_finalized_is_a_billing_state(self):
        lease_ = lease(
            state=LeaseState.TERMINATED, billing_state=BillingState.FINALIZED
        )
        self.assertEqual(lease_.billing_state, BillingState.FINALIZED)

    def test_all_states_present(self):
        expected = {
            "draft",
            "quoted",
            "approved",
            "provisioning",
            "bootstrapping",
            "ready",
            "leased",
            "running",
            "checkpointing",
            "suspended",
            "archived",
            "terminated",
            "failed",
            "termination_unconfirmed",
        }
        self.assertEqual({s.value for s in LeaseState}, expected)


class TestRiskDecisionAndApproval(unittest.TestCase):
    def test_risk_decision_allows_with_approval(self):
        d = RiskDecision(risk=RiskLevel.CRITICAL, allowed=True, requires_approval=True)
        self.assertTrue(d.requires_approval)
        self.assertEqual(d.risk, RiskLevel.CRITICAL)

    def test_approval_receipt_requires_owner(self):
        with self.assertRaisesRegex(ContractValidationError, "ownerId"):
            ApprovalReceipt(id="r", subject_id="s", owner_id="", approved=True)

    def test_approval_receipt_round_trip(self):
        original = ApprovalReceipt(
            id="r",
            subject_id="s",
            owner_id="o",
            approved=True,
            scope=("stop", "suspend"),
        )
        self.assertEqual(decode_contract(encode_contract(original)), original)


class TestUnavailableNeverMeansSuccess(unittest.TestCase):
    def test_unavailable_backend_is_explicit(self):
        req = request()
        o = offer()
        self.assertNotEqual(o.availability, ComponentStatus.AVAILABLE)
        unavailable = ComputeOffer(
            id="o2",
            request_id=req.id,
            provider="proxmox",
            resources=resources(),
            hourly_cost_usd=Decimal("0"),
            estimated_total_usd=Decimal("0"),
            availability=ComponentStatus.UNAVAILABLE,
            caveats=("hypervisor non rilevato",),
        )
        self.assertEqual(unavailable.availability, ComponentStatus.UNAVAILABLE)
