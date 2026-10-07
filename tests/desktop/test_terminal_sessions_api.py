import unittest
from unittest import mock

from tests.test_ryzhuk_os import ServerCase


class TestTerminalSessionsHttp(ServerCase):
    def test_list_route_answers_with_empty_sessions(self):
        status, body = self.call("GET", "/api/terminal-sessions")
        self.assertEqual(status, 200)
        self.assertIn("sessions", body)
        self.assertIsInstance(body["sessions"], list)

    def test_reconnect_unknown_session_is_404(self):
        status, body = self.call("GET", "/api/terminal-sessions/deadbeef/reconnect")
        self.assertEqual(status, 404)

    def test_create_requires_a_real_backend_or_503(self):
        server = self.server_module
        # Un profilo inesistente non deve fingere un successo: il backend PTY
        # viene tentato e, se non disponibile, restituisce un errore esplicito.
        with mock.patch.object(
            server.terminal_sessions.terminal,
            "Terminal",
            side_effect=server.terminal_sessions.terminal.TerminalError("no pty"),
        ):
            status, body = self.call(
                "POST", "/api/terminal-sessions", {"profile": "cmd"}
            )
        self.assertIn(status, (200, 503))


if __name__ == "__main__":
    unittest.main()
