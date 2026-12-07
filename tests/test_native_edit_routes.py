"""Verifiche offline dei percorsi reali di salvataggio operatore e missioni.

Non usa API esterne, provider, browser o servizi a pagamento.
"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ryzhuk_os import files
from ryzhuk_os.mission import Mission
from ryzhuk_os.native_edit import EditConflict, NativeEditor


class _SettingStore:
    def __init__(self, level: str = "on") -> None:
        self.level = level

    def setting(self, key: str):
        if key == "cap.codice":
            return self.level
        return None


def _mission(root: Path, level: str = "on") -> Mission:
    # Isolate the real Mission._write_file/_read_file without starting models.
    mission = object.__new__(Mission)
    mission.store = _SettingStore(level)
    mission.hub = SimpleNamespace(_project_root=lambda: root)
    mission.boss = {"id": "agent-1", "params": {}}
    mission.work_order_id = "work-1"
    mission.id = "test-mission"
    mission.running = True
    mission.waiting = ""
    mission.audit_entries = []
    mission.note = mission.audit_entries.append
    return mission


class NativeEditRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "sample.py").write_text("before\n", encoding="utf-8")

    def test_operator_save_uses_journal_and_protects_stale_sha(self) -> None:
        opened = files.read(self.root, "sample.py")
        first = files.write(self.root, "sample.py", "operator\n", expected_sha256=opened["sha256"])
        self.assertTrue(first["sha256"])
        self.assertTrue((self.root / ".ryzhuk-native-edits").is_dir())
        with self.assertRaises(files.FileError):
            files.write(self.root, "sample.py", "stale\n", expected_sha256=opened["sha256"])
        self.assertEqual((self.root / "sample.py").read_text(), "operator\n")

    def test_unchanged_operator_save_preserves_revision(self) -> None:
        opened = files.read(self.root, "sample.py")
        saved = files.write(self.root, "sample.py", "before\n", expected_sha256=opened["sha256"])
        self.assertEqual(saved["sha256"], opened["sha256"])
        archive = self.root / ".ryzhuk-native-edits"
        self.assertFalse(list(archive.glob("*.json")))

    def test_mission_read_returns_sha_for_safe_update(self) -> None:
        mission = _mission(self.root)
        opened = files.read(self.root, "sample.py")
        description = mission._read_file({"percorso": "sample.py"})
        self.assertIn(opened["sha256"], description)

    def test_operator_and_agent_use_same_lock_and_revision(self) -> None:
        editor = NativeEditor(self.root)
        opened = files.read(self.root, "sample.py")
        agent = editor.propose_write(
            work_order_id="work-1",
            agent_id="agent-1",
            path="sample.py",
            text="agent\n",
            expected_sha256=opened["sha256"],
        )
        files.write(self.root, "sample.py", "operator\n", expected_sha256=opened["sha256"])
        with self.assertRaises(EditConflict):
            editor.apply(agent, authorize=lambda _: True)

    def test_mission_requires_explicit_sha(self) -> None:
        mission = _mission(self.root)
        result = mission._write_file({"percorso": "sample.py", "testo": "invalid\n"})
        self.assertIn("sha256_atteso", result)
        self.assertEqual((self.root / "sample.py").read_text(), "before\n")

    def test_mission_uses_sha_from_read(self) -> None:
        mission = _mission(self.root)
        opened = files.read(self.root, "sample.py")
        result = mission._write_file(
            {
                "percorso": "sample.py",
                "testo": "agent\n",
                "sha256_atteso": opened["sha256"],
            }
        )
        self.assertTrue(result.startswith("ok:"), result)
        self.assertEqual((self.root / "sample.py").read_text(), "agent\n")
        self.assertTrue(any("autorizzata" in msg for msg in mission.audit_entries))

    def test_mission_stale_sha_cannot_overwrite(self) -> None:
        mission = _mission(self.root)
        old = files.read(self.root, "sample.py")["sha256"]
        files.write(self.root, "sample.py", "newer\n", expected_sha256=old)
        result = mission._write_file(
            {"percorso": "sample.py", "testo": "agent\n", "sha256_atteso": old}
        )
        self.assertIn("errore:", result)
        self.assertEqual((self.root / "sample.py").read_text(), "newer\n")

    def test_mission_code_permission_off_denies_write(self) -> None:
        mission = _mission(self.root, "off")
        fingerprint = hashlib.sha256(b"before\n").hexdigest()
        result = mission._write_file(
            {"percorso": "sample.py", "testo": "agent\n", "sha256_atteso": fingerprint}
        )
        self.assertIn("permesso codice disattivato", result)
        self.assertEqual((self.root / "sample.py").read_text(), "before\n")

    def test_mission_code_permission_ask_stops_execution(self) -> None:
        mission = _mission(self.root, "ask")
        result = mission._write_file({"percorso": "sample.py", "testo": "agent\n"})
        self.assertIn("attesa", result)
        self.assertFalse(mission.running)
        self.assertIn("sample.py", mission.waiting)
        self.assertEqual((self.root / "sample.py").read_text(), "before\n")

    def test_mission_new_file_requires_explicit_create(self) -> None:
        mission = _mission(self.root)
        denied = mission._write_file({"percorso": "new.py", "testo": "test\n"})
        self.assertIn("sha256_atteso", denied)
        accepted = mission._write_file({"percorso": "new.py", "testo": "test\n", "nuovo": True})
        self.assertTrue(accepted.startswith("ok:"), accepted)
        repeat = mission._write_file({"percorso": "new.py", "testo": "changed\n", "nuovo": True})
        self.assertIn("errore", repeat)
        self.assertEqual((self.root / "new.py").read_text(), "test\n")


if __name__ == "__main__":
    unittest.main()
