import json
import unittest
from pathlib import Path

from ryzhuk_os.contracts import decode_contract


class TestConformanceFixtures(unittest.TestCase):
    def test_valid_peer_fixtures_decode(self):
        root = Path(__file__).parents[1] / "fixtures" / "peer_contracts"
        names = (
            "peer_identity.v1.json",
            "peer_card.v1.json",
            "development_result.v1.json",
            "peer_envelope.v1.json",
        )
        for name in names:
            with self.subTest(name=name):
                payload = json.loads((root / name).read_text(encoding="utf-8"))
                self.assertIsNotNone(decode_contract(payload))


if __name__ == "__main__":
    unittest.main()
