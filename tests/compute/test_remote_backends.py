"""Backend cloud, GPU e IaC (Task 10)."""

from __future__ import annotations

import unittest
from decimal import Decimal

from ryzhuk_os.compute.adapters.cloud_backends import (
    CloudAdapter,
    CloudProviderError,
    CloudQuote,
    IaCPlan,
    normalize_quote,
)
from ryzhuk_os.contracts.compute import (
    ComponentStatus,
    ComputeRequest,
    ComputeResources,
)


def resources() -> ComputeResources:
    return ComputeResources(os="linux", cpu_cores=4, ram_gb=16, vram_gb=16, disk_gb=100)


def request() -> ComputeRequest:
    from ryzhuk_os.contracts.work_order import RiskLevel

    return ComputeRequest(
        id="req-1",
        purpose="training",
        owner_id="owner-1",
        resources=resources(),
        risk=RiskLevel.MEDIUM,
        max_cost_usd=Decimal("50"),
        duration_hours=2,
        idempotency_key="req-1/x",
    )


def quote(region="us-east-1", quotas_ok=True) -> CloudQuote:
    return CloudQuote("aws", region, Decimal("2.00"), Decimal("0.50"), 100, quotas_ok)


class TestNormalization(unittest.TestCase):
    def test_raw_quote_normalizes_to_cloud_quote(self):
        raw = {
            "region": "eu-west-1",
            "hourlyUsd": "3.00",
            "egressEstimateUsd": "0.10",
            "storageGb": 200,
            "quotasOk": True,
            "tags": ["team=x"],
        }
        q = normalize_quote(raw, "aws")
        self.assertEqual(q.hourly_usd, Decimal("3.00"))
        self.assertEqual(q.tags, ("team=x",))


class TestCloudAdapterQuoting(unittest.TestCase):
    def test_no_api_is_unknown_not_available(self):
        adapter = CloudAdapter("aws")
        self.assertEqual(adapter.availability(), ComponentStatus.UNKNOWN)

    def test_quota_exceeded_makes_offer_unavailable(self):
        adapter = CloudAdapter("aws", quote_fn=lambda r: quote(quotas_ok=False))
        offer = adapter.quote(request())
        self.assertEqual(offer.availability, ComponentStatus.UNAVAILABLE)

    def test_quote_sums_hourly_plus_egress(self):
        adapter = CloudAdapter("aws", quote_fn=lambda r: quote())
        offer = adapter.quote(request())
        # 2.00 * 2 ore + 0.50 egress = 4.50
        self.assertEqual(offer.estimated_total_usd, Decimal("4.50"))

    def test_provision_without_fn_raises(self):
        adapter = CloudAdapter("aws", quote_fn=lambda r: quote())
        offer = adapter.quote(request())
        with self.assertRaises(CloudProviderError):
            adapter.provision(request(), offer)


class TestIaCPlanRequiresReview(unittest.TestCase):
    def test_apply_without_review_is_rejected(self):
        plan = IaCPlan(plan_json={"a": 1}, resources_to_create=3)
        with self.assertRaises(CloudProviderError):
            plan.apply()

    def test_apply_after_review_succeeds(self):
        plan = IaCPlan(plan_json={"a": 1}, resources_to_create=3).approve()
        result = plan.apply()
        self.assertTrue(result["applied"])
        self.assertEqual(result["resources"], 3)


class TestDestroyVerification(unittest.TestCase):
    def test_destroy_confirmed_via_fn(self):
        def destroy(resource_id):
            return False  # risorse residue presenti: distruzione non confermata

        adapter = CloudAdapter("aws", quote_fn=lambda r: quote(), destroy_fn=destroy)
        self.assertFalse(adapter.destroy("res-1"))

    def test_destroy_ok_when_no_fn(self):
        adapter = CloudAdapter("aws", quote_fn=lambda r: quote())
        self.assertTrue(adapter.destroy("res-1"))


if __name__ == "__main__":
    unittest.main()
