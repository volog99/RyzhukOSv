import unittest

from ryzhuk_os.contracts.model_management import DatasetManifest
from ryzhuk_os.revocation import RevocationTracker


def _manifest(manifest_id="d1", sources=("s1", "s2")):
    return DatasetManifest(id=manifest_id, sources=sources)


class TestRevocation(unittest.TestCase):
    def test_a_revoked_source_invalidates_its_dataset(self):
        tracker = RevocationTracker()
        tracker.revoke("s1")
        self.assertTrue(tracker.dataset_affected(_manifest(sources=("s1", "s2"))))
        self.assertFalse(tracker.dataset_affected(_manifest(sources=("s3",))))

    def test_the_impact_report_lists_datasets_and_models(self):
        tracker = RevocationTracker()
        tracker.revoke("s1")
        manifests = [_manifest("d1", ("s1", "s2")), _manifest("d2", ("s3",))]
        models = {"m1": ("d1",), "m2": ("d2",)}
        report = tracker.impact_report(manifests, models)
        self.assertEqual(report["affected_datasets"], ["d1"])
        self.assertEqual(report["affected_models"], ["m1"])
        self.assertEqual(report["action"], "rebuild")

    def test_weight_deletion_is_never_claimed(self):
        tracker = RevocationTracker()
        tracker.revoke("s1")
        report = tracker.impact_report([_manifest(sources=("s1",))], {})
        self.assertFalse(report["weight_deletion_claimed"])

    def test_no_revocation_means_no_impact(self):
        tracker = RevocationTracker()
        report = tracker.impact_report([_manifest()], {})
        self.assertEqual(report["action"], "none")


if __name__ == "__main__":
    unittest.main()
