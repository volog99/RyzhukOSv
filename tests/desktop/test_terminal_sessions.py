"""Session manager per terminali persistenti (Task 2).

Testa profili (PowerShell/CMD/Bash/WSL/SSH), persistenza tra riconnessioni,
cursore di riconnessione, resize, cancellazione, exit code, transcript limitato
e redatto, e pulizia dei processi.
"""

from __future__ import annotations

import shutil
import unittest
from unittest import mock

from ryzhuk_os.terminal import default_shell as terminal_default_shell
from ryzhuk_os.terminal_sessions import (
    TerminalSession,
    TerminalSessionManager,
    profile_argv,
    redact_transcript,
)

# I profili "cmd"/"powershell" mappano su eseguibili Windows (cmd.exe,
# powershell.exe): su una macchina che non li ha (es. il runner Linux della
# CI) avviare davvero quella sessione non e' possibile, non e' un difetto
# della ricerca della shell (che su Linux trova /bin/bash regolarmente).
_HAS_CMD_EXE = shutil.which("cmd.exe") is not None
_HAS_POWERSHELL_EXE = shutil.which("powershell.exe") is not None


class TestProfiles(unittest.TestCase):
    def test_known_profiles_map_to_shells(self):
        self.assertIn("cmd.exe", profile_argv("cmd"))
        self.assertIn("powershell.exe", profile_argv("powershell"))
        self.assertIn("bash", profile_argv("bash"))

    def test_wsl_and_ssh_are_recognized(self):
        self.assertEqual(profile_argv("wsl"), ["wsl.exe"])
        self.assertEqual(profile_argv("ssh")[0], "ssh")

    def test_unknown_profile_falls_back_to_default(self):
        # Il fallback equivale alla shell di sistema (qualsiasi sia la sua
        # forma).
        self.assertEqual(
            profile_argv("definitely-not-a-shell"), terminal_default_shell()
        )


class TestRedaction(unittest.TestCase):
    def test_secret_is_redacted_from_transcript(self):
        cleaned = redact_transcript("token " + "f" * 32 + " end")
        self.assertNotIn("f" * 32, cleaned)

    def test_plain_text_is_untouched(self):
        self.assertEqual(redact_transcript("cd progetto"), "cd progetto")


class TestTerminalSessionManager(unittest.TestCase):
    def _manager(self):
        return TerminalSessionManager(max_transcript=2048)

    @unittest.skipUnless(
        _HAS_POWERSHELL_EXE,
        "powershell.exe non presente su questa macchina (profilo Windows)",
    )
    def test_create_and_get_session(self):
        mgr = self._manager()
        session_id = mgr.create("powershell")
        session = mgr.get(session_id)
        self.assertIsNotNone(session)
        self.assertEqual(session.profile, "powershell")

    @unittest.skipUnless(
        _HAS_CMD_EXE, "cmd.exe non presente su questa macchina (profilo Windows)"
    )
    def test_session_persists_across_reconnect(self):
        mgr = self._manager()
        sid = mgr.create("cmd")
        first = mgr.get(sid)
        second = mgr.get(sid)
        # Stesso oggetto sottostante: lo stato sopravvive a una
        # "riconnessione".
        self.assertIs(first, second)

    @unittest.skipUnless(
        _HAS_POWERSHELL_EXE and _HAS_CMD_EXE,
        "cmd.exe/powershell.exe non presenti su questa macchina (profili Windows)",
    )
    def test_list_sessions(self):
        mgr = self._manager()
        mgr.create("powershell")
        mgr.create("cmd")
        self.assertEqual(len(mgr.list_sessions()), 2)

    def test_close_removes_session_and_cleans_process(self):
        mgr = self._manager()
        with mock.patch("ryzhuk_os.terminal_sessions.terminal.Terminal") as fake_term:
            fake_term.return_value.alive.return_value = True
            sid = mgr.create("cmd")
            session = mgr.get(sid)
            session._term = fake_term.return_value
            mgr.close(sid)
            self.assertIsNone(mgr.get(sid))
            fake_term.return_value.close.assert_called_once()

    def test_close_unknown_session_is_idempotent(self):
        mgr = self._manager()
        mgr.close("nope")  # non deve sollevare

    def test_exit_code_is_captured_and_distinct_from_none(self):
        session = TerminalSession("cmd", max_transcript=1024)
        session.exit_code = 0
        self.assertEqual(session.exit_code, 0)
        unknown = TerminalSession("cmd", max_transcript=1024)
        self.assertIsNone(unknown.exit_code)

    def test_transcript_is_bounded(self):
        session = TerminalSession("cmd", max_transcript=32)
        for _ in range(5):
            session._append(b"A" * 16)
        self.assertLessEqual(len(session.transcript), 32)

    def test_reconnect_cursor_tracks_bytes_seen(self):
        session = TerminalSession("cmd", max_transcript=1024)
        session._append(b"hello ")
        cursor = session.reconnect_cursor
        self.assertEqual(cursor, len(session.transcript))


class TestTerminalSessionAttach(unittest.TestCase):
    def test_attach_replays_from_the_cursor_then_streams_redacted_text(self):
        session = TerminalSession("cmd", max_transcript=1024)
        session._append(b"uno ")
        replay, listener = session.attach(0)
        self.assertEqual(replay, "uno ")
        session._append(b"due " + b"f" * 32)
        live = listener.get(timeout=1)
        self.assertEqual(live.split(" ")[0], "due")
        self.assertNotIn("f" * 32, live)
        again, _ = session.attach(len("uno "))
        self.assertTrue(again.startswith("due"))

    def test_the_cursor_is_absolute_across_truncation(self):
        session = TerminalSession("cmd", max_transcript=8)
        session._append(b"abcdefghij")
        session._append(b"klmnop")
        self.assertEqual(session.reconnect_cursor, 16)
        replay, _ = session.attach(14)
        self.assertEqual(replay, "op")
        # il cursore e' ormai fuori dal trascritto
        stale, _ = session.attach(0)
        self.assertEqual(stale, session.transcript)

    def test_a_multibyte_char_split_across_chunks_is_kept(self):
        session = TerminalSession("cmd", max_transcript=64)
        raw = "è".encode()
        session._append(raw[:1])
        session._append(raw[1:])
        self.assertEqual(session.transcript, "è")

    def test_detach_and_finish_notify_listeners(self):
        session = TerminalSession("cmd", max_transcript=64)
        _, first = session.attach(0)
        _, second = session.attach(0)
        session.detach(second)
        session._finish()
        self.assertIsNone(first.get(timeout=1))
        self.assertTrue(second.empty())
        _, late = session.attach(0)
        self.assertIsNone(late.get(timeout=1))


class TestTerminalSessionLifecycle(unittest.TestCase):
    def test_cancel_stops_a_running_session(self):
        session = TerminalSession("cmd", max_transcript=1024)
        with mock.patch.object(session, "_term") as fake_term:
            fake_term.alive.return_value = True
            session.cancel()
            self.assertTrue(session.cancelled)
            fake_term.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
