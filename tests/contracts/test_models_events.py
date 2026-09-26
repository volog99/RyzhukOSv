import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.events import EventEnvelope
from ryzhuk_os.contracts.models import ModelDescriptor, ModelLifecycle


class TestModelsAndEvents(unittest.TestCase):
    def test_model_identity_and_snapshot_survive_round_trip(self):
        model = ModelDescriptor(
            id="openrouter:author/model",
            provider="openrouter",
            commercial_name="Author Model",
            model_id="author/model:free",
            snapshot="2026-09-22",
            modalities=("text",),
            capabilities=("structured-output",),
            context_window=128_000,
            pricing={"inputUsdPerMillion": "0", "outputUsdPerMillion": "0"},
            observed_at="2026-09-22T10:00:00Z",
            source="openrouter-models-api",
            lifecycle=ModelLifecycle.STABLE,
        )
        self.assertEqual(decode_contract(encode_contract(model)), model)

    def test_event_is_cloudevents_compatible(self):
        event = EventEnvelope.new(
            event_type="ryzhukos.work_order.created.v1",
            source="ryzhukos://ryzhuk_os",
            subject="work-order/wo-1",
            data={"workOrderId": "wo-1"},
            correlation_id="corr-1",
        )
        payload = event.to_dict()
        self.assertEqual(payload["specversion"], "1.0")
        self.assertEqual(decode_contract(encode_contract(event)), event)

    def test_event_without_type_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "event_type"):
            EventEnvelope.new("", "ryzhukos://ryzhuk_os", "subject", {}, "corr")
