import unittest

from ryzhuk_os.artifact_store import ArtifactStore, content_hash


class TestArtifactStore(unittest.TestCase):
    def setUp(self):
        self.store = ArtifactStore()

    def test_put_returns_a_deterministic_hash(self):
        digest = self.store.put(b"checkpoint")
        self.assertEqual(digest, content_hash(b"checkpoint"))

    def test_get_returns_the_same_content(self):
        digest = self.store.put(b"checkpoint")
        self.assertEqual(self.store.get(digest), b"checkpoint")

    def test_a_missing_blob_raises(self):
        with self.assertRaises(KeyError):
            self.store.get("deadbeef")

    def test_verify_checks_the_content(self):
        digest = content_hash(b"data")
        self.assertTrue(self.store.verify(b"data", digest))
        self.assertFalse(self.store.verify(b"altro", digest))


if __name__ == "__main__":
    unittest.main()
