import unittest

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.event_envelope import ExperienceEvent, deterministic_id


def _event(**overrides):
    base = {
        "event_id": "e1",
        "timestamp": "2026-09-23T10:00:00Z",
        "trace_id": "t1",
        "event_type": "tool_call",
    }
    base.update(overrides)
    return ExperienceEvent(**base)


class TestExperienceEvent(unittest.TestCase):
    def test_round_trips_through_the_codec(self):
        event = _event(sensitivity="sensitive", training_eligibility="eligible")
        self.assertEqual(decode_contract(encode_contract(event)), event)

    def test_missing_required_fields_are_rejected(self):
        with self.assertRaises(ContractValidationError):
            ExperienceEvent(
                event_id="",
                timestamp="2026-09-23T10:00:00Z",
                trace_id="t",
                event_type="x",
            )
        with self.assertRaises(ContractValidationError):
            ExperienceEvent(event_id="e", timestamp="", trace_id="t", event_type="x")

    def test_a_malformed_timestamp_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            _event(timestamp="not-a-time")

    def test_an_unknown_sensitivity_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            _event(sensitivity="top-secret")

    def test_an_unknown_training_eligibility_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            _event(training_eligibility="maybe")

    def test_deterministic_id_is_stable_and_content_bound(self):
        first = deterministic_id("tool_call", "2026-09-23T10:00:00Z", "abc")
        second = deterministic_id("tool_call", "2026-09-23T10:00:00Z", "abc")
        other = deterministic_id("tool_call", "2026-09-23T10:00:00Z", "xyz")
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)


if __name__ == "__main__":
    unittest.main()
