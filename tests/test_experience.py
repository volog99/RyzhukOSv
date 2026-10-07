import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.experience import ExperienceRecord, ExperienceStore, contains_secret


def _record(record_id, text="", category="conversazione", expires_at=""):
    return ExperienceRecord(
        id=record_id, category=category, text=text, expires_at=expires_at
    )


class TestExperienceStore(unittest.TestCase):
    def setUp(self):
        self.store = ExperienceStore()

    def test_capture_is_append_only(self):
        self.store.capture(_record("e1", "testo"))
        with self.assertRaises(ContractValidationError):
            self.store.capture(_record("e1", "altro"))

    def test_a_record_with_a_secret_is_quarantined(self):
        self.store.capture(_record("e1", "chiave: sk-1234567890"))
        record = self.store.normalize("e1")
        self.assertEqual(record.state, "quarantined")

    def test_a_clean_record_is_normalized(self):
        self.store.capture(_record("e1", "il server ascolta sulla 8801"))
        self.assertEqual(self.store.normalize("e1").state, "normalized")

    def test_only_a_captured_record_can_be_normalized(self):
        self.store.capture(_record("e1", "ok"))
        self.store.normalize("e1")
        with self.assertRaises(ContractValidationError):
            self.store.normalize("e1")

    def test_only_a_normalized_record_can_be_verified(self):
        self.store.capture(_record("e1", "ok"))
        with self.assertRaises(ContractValidationError):
            self.store.verify("e1")

    def test_a_revoked_record_is_not_eligible(self):
        self.store.capture(_record("e1", "ok"))
        self.store.normalize("e1")
        self.store.verify("e1")
        self.store.mark_training_eligible("e1")
        self.store.revoke("e1")
        self.assertEqual(self.store.eligible_records(), ())

    def test_eligible_records_include_only_training_eligible(self):
        self.store.capture(_record("e1", "ok"))
        self.store.normalize("e1")
        self.store.verify("e1")
        self.store.mark_training_eligible("e1")
        self.store.capture(_record("e2", "non pronto"))
        eligible = self.store.eligible_records()
        self.assertEqual([r.id for r in eligible], ["e1"])

    def test_an_expired_record_is_not_eligible(self):
        self.store.capture(_record("e1", "ok", expires_at="2000-01-01T00:00:00Z"))
        self.store.normalize("e1")
        self.store.verify("e1")
        self.store.mark_training_eligible("e1")
        self.assertEqual(self.store.eligible_records(), ())

    def test_contains_secret_spots_common_markers(self):
        self.assertTrue(contains_secret("la chiave è sk-abc"))
        self.assertFalse(contains_secret("il server ascolta sulla 8801"))


if __name__ == "__main__":
    unittest.main()
