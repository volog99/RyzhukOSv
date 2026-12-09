"""Contratti della porta unica dei costi (S01): `Reservation` e `Settlement`.

Casi della sez. 9 dello spec: una riserva oltre il tetto e' negata, un
`settle` senza riserva e' rifiutato, un costo sconosciuto non vale mai zero.
"""

from __future__ import annotations

import json
import unittest
from decimal import Decimal
from pathlib import Path

import jsonschema

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.costs import CostLedgerEntry, Reservation, Settlement

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "cost-reservation.schema.json"
)


def _reservation(**overrides) -> Reservation:
    base = dict(
        id="res-1",
        provider="anthropic",
        model="claude-opus-5",
        estimated_cost_usd=Decimal("0.014"),
        estimated_cost_eur=Decimal("0.014"),
        month_spent_eur=Decimal("2.5"),
        monthly_cap_eur=Decimal("10"),
        usd_per_eur=Decimal("1"),
        decision="allow",
        expires_at="2026-12-09T10:15:00+00:00",
        estimate_source="listino",
    )
    base.update(overrides)
    return Reservation(**base)


def _settlement(**overrides) -> Settlement:
    base = dict(
        reservation_id="res-1",
        provider="anthropic",
        model="claude-opus-5",
        actual_cost_usd=Decimal("0.012"),
        cost_source="listino",
        input_tokens=700,
        output_tokens=350,
    )
    base.update(overrides)
    return Settlement(**base)


class TestReservation(unittest.TestCase):
    def test_round_trip(self):
        reservation = _reservation()
        self.assertEqual(decode_contract(encode_contract(reservation)), reservation)

    def test_a_reservation_over_the_cap_is_rejected_when_allowed(self):
        with self.assertRaises(ContractValidationError):
            _reservation(month_spent_eur=Decimal("9.99"), estimated_cost_eur=Decimal("0.02"))

    def test_a_reservation_over_the_cap_is_rejected_when_asked(self):
        with self.assertRaises(ContractValidationError):
            _reservation(
                month_spent_eur=Decimal("10"),
                estimated_cost_eur=Decimal("0.01"),
                decision="ask",
                reason="soglia",
            )

    def test_a_denied_reservation_over_the_cap_is_valid(self):
        reservation = _reservation(
            month_spent_eur=Decimal("9.99"),
            estimated_cost_eur=Decimal("0.02"),
            decision="deny",
            reason="tetto del mese",
        )
        self.assertEqual(reservation.decision, "deny")

    def test_a_free_call_passes_even_with_the_cap_used_up(self):
        reservation = _reservation(
            provider="ollama",
            model="qwen3.5:9b",
            estimated_cost_usd=Decimal("0"),
            estimated_cost_eur=Decimal("0"),
            month_spent_eur=Decimal("12"),
            estimate_source="gratuito",
        )
        self.assertEqual(reservation.decision, "allow")

    def test_a_pessimistic_estimate_is_never_zero(self):
        with self.assertRaises(ContractValidationError):
            _reservation(
                estimated_cost_usd=Decimal("0"),
                estimated_cost_eur=Decimal("0"),
                estimate_source="pessimistico",
            )

    def test_ask_and_deny_need_a_reason(self):
        for decision in ("ask", "deny"):
            with self.subTest(decision=decision), self.assertRaises(ContractValidationError):
                _reservation(decision=decision, reason="  ")

    def test_an_unknown_decision_or_source_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            _reservation(decision="forse")
        with self.assertRaises(ContractValidationError):
            _reservation(estimate_source="a occhio")

    def test_negative_amounts_and_a_bad_rate_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            _reservation(estimated_cost_usd=Decimal("-0.01"))
        with self.assertRaises(ContractValidationError):
            _reservation(usd_per_eur=Decimal("0"))

    def test_empty_identity_and_expiry_are_rejected(self):
        for field_name in ("id", "provider", "model", "expires_at"):
            with self.subTest(field=field_name), self.assertRaises(ContractValidationError):
                _reservation(**{field_name: ""})


class TestSettlement(unittest.TestCase):
    def test_round_trip(self):
        settlement = _settlement()
        self.assertEqual(decode_contract(encode_contract(settlement)), settlement)

    def test_settle_without_a_reservation_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            _settlement(reservation_id="")
        with self.assertRaises(ContractValidationError):
            decode_contract(
                {
                    "contractType": "cost-settlement",
                    "schemaVersion": "1.0",
                    "data": {"provider": "anthropic", "model": "m", "actualCostUsd": "0.1"},
                }
            )

    def test_a_pessimistic_cost_is_never_zero(self):
        with self.assertRaises(ContractValidationError):
            _settlement(actual_cost_usd=Decimal("0"), cost_source="pessimistico")

    def test_negative_values_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            _settlement(actual_cost_usd=Decimal("-1"))
        with self.assertRaises(ContractValidationError):
            _settlement(input_tokens=-1)

    def test_an_unknown_source_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            _settlement(cost_source="boh")


class TestLedgerEntryLinksTheReservation(unittest.TestCase):
    def test_reservation_and_source_survive_the_round_trip(self):
        entry = CostLedgerEntry(
            id="cl-1",
            provider="anthropic",
            model="claude-opus-5",
            actual_cost=Decimal("0.01"),
            reservation_id="res-1",
            cost_source="listino",
        )
        data = entry.to_dict()
        self.assertEqual((data["reservationId"], data["costSource"]), ("res-1", "listino"))
        self.assertEqual(decode_contract(encode_contract(entry)), entry)

    def test_old_entries_without_the_new_fields_still_decode(self):
        entry = CostLedgerEntry.from_dict({"id": "cl-0", "provider": "p", "model": "m"})
        self.assertEqual((entry.reservation_id, entry.cost_source), ("", ""))


class TestSchema(unittest.TestCase):
    def setUp(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        self.validator = jsonschema.Draft202012Validator(schema)

    def test_both_contracts_match_the_schema(self):
        for contract in (_reservation(), _settlement()):
            with self.subTest(contract=type(contract).__name__):
                self.validator.validate(contract.to_dict())

    def test_the_schema_rejects_a_settlement_without_reservation(self):
        data = _settlement().to_dict()
        data.pop("reservationId")
        with self.assertRaises(jsonschema.ValidationError):
            self.validator.validate(data)


if __name__ == "__main__":
    unittest.main()
