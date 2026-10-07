import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.vault import EventVault


class TestEventVaultPersistence(unittest.TestCase):
    def test_a_vault_with_a_key_round_trips_encrypted(self):
        key = EventVault.generate_key()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vault.jsonl"
            vault = EventVault(path=path, key=key)
            vault.append({"event_id": "e1", "text": "segreto"})
            # il file su disco non contiene il testo in chiaro
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("segreto", raw)
            # ricaricato con la stessa chiave
            restored = EventVault.load(path, key=key)
            self.assertEqual(restored.size(), 1)
            self.assertTrue(restored.verify())

    def test_loading_with_the_wrong_key_is_rejected(self):
        key = EventVault.generate_key()
        other = EventVault.generate_key()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vault.jsonl"
            vault = EventVault(path=path, key=key)
            vault.append({"event_id": "e1", "text": "x"})
            with self.assertRaises(ValueError):
                EventVault.load(path, key=other)

    def test_a_plain_vault_round_trips_without_a_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vault.jsonl"
            vault = EventVault(path=path)
            vault.append({"event_id": "e1", "text": "pubblico"})
            restored = EventVault.load(path)
            self.assertEqual(
                restored.events(), [{"event_id": "e1", "text": "pubblico"}]
            )

    def test_the_chain_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vault.jsonl"
            vault = EventVault(path=path)
            vault.append({"event_id": "e1"})
            vault.append({"event_id": "e2"})
            restored = EventVault.load(path)
            self.assertTrue(restored.verify())
            self.assertEqual(restored.size(), 2)


if __name__ == "__main__":
    unittest.main()
