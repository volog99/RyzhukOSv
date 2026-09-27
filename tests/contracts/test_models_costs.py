import unittest
from decimal import Decimal

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.costs import CostEstimate, CostLedgerEntry, PricingCalendarRow


class TestPricingCalendarRow(unittest.TestCase):
    def test_round_trip(self):
        row = PricingCalendarRow(
            provider="deepseek",
            model="deepseek-v4-pro",
            input_usd_per_million=Decimal("1.32"),
            output_usd_per_million=Decimal("3.96"),
            cache_read_usd_per_million=Decimal("0.044"),
            off_peak_multiplier=Decimal("0.5"),
            verified_at="2026-09-26",
        )
        self.assertEqual(decode_contract(encode_contract(row)), row)

    def test_negative_price_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            PricingCalendarRow(
                provider="deepseek",
                model="deepseek-v4-pro",
                input_usd_per_million=Decimal("-1"),
                output_usd_per_million=Decimal("1"),
            )


class TestCostLedgerEntry(unittest.TestCase):
    def _entry(self, **overrides):
        base = dict(
            id="cl-1",
            provider="deepseek",
            model="deepseek-v4-pro",
            role="agent",
            input_tokens=100,
            output_tokens=50,
            price_window="peak",
            estimated_cost=Decimal("0.001"),
            actual_cost=Decimal("0.001"),
            result_quality="good",
        )
        base.update(overrides)
        return CostLedgerEntry(**base)

    def test_round_trip(self):
        entry = self._entry()
        self.assertEqual(decode_contract(encode_contract(entry)), entry)

    def test_local_call_can_be_free(self):
        entry = self._entry(
            provider="ollama",
            model="qwen3.5:9b",
            estimated_cost=Decimal("0"),
            actual_cost=Decimal("0"),
        )
        self.assertEqual(entry.actual_cost, Decimal("0"))

    def test_unknown_result_quality_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            self._entry(result_quality="mah")

    def test_negative_cost_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            self._entry(actual_cost=Decimal("-0.01"))


class TestCostEstimate(unittest.TestCase):
    def test_allow_needs_no_reason(self):
        estimate = CostEstimate(
            now_cost=Decimal("0.01"),
            economy_window_starts_at="2026-09-28T04:00:00Z",
            economy_window_cost=Decimal("0.005"),
            saving=Decimal("0.005"),
            decision="allow",
        )
        self.assertEqual(estimate.reason, "")

    def test_deny_without_a_reason_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            CostEstimate(
                now_cost=Decimal("0.01"),
                economy_window_starts_at="",
                economy_window_cost=Decimal("0.01"),
                saving=Decimal("0"),
                decision="deny",
            )

    def test_unknown_decision_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            CostEstimate(
                now_cost=Decimal("0"),
                economy_window_starts_at="",
                economy_window_cost=Decimal("0"),
                saving=Decimal("0"),
                decision="maybe",
                reason="x",
            )

    def test_round_trip(self):
        estimate = CostEstimate(
            now_cost=Decimal("0.02"),
            economy_window_starts_at="2026-09-28T04:00:00Z",
            economy_window_cost=Decimal("0.01"),
            saving=Decimal("0.01"),
            decision="ask",
            reason="oltre la soglia",
        )
        self.assertEqual(decode_contract(encode_contract(estimate)), estimate)


if __name__ == "__main__":
    unittest.main()
