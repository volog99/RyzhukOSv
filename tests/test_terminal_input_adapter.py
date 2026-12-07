"""Tests for the standalone terminal-input adapter (no shell execution)."""

import unittest

from ryzhuk_os.terminal_input_adapter import (
    InvalidTerminalCommand,
    validate_terminal_command,
)


class TerminalInputAdapterTests(unittest.TestCase):
    def test_accepts_shell_commands(self):
        for command in (
            "pytest -q",
            "[[ -f README.md ]] && echo ok",
            "[ -d . ]",
            "echo '{\\\"ok\\\":true}'",
            "git status",
        ):
            with self.subTest(command=command):
                self.assertEqual(command, validate_terminal_command(command))

    def test_rejects_structured_arguments(self):
        for command in (
            '[{"command":"pwd"}]',
            '[["pwd"]]',
            '{ "a": 1 }',
            '{"command":"pwd"}',
            '["pwd"]',
        ):
            with self.subTest(command=command):
                with self.assertRaises(InvalidTerminalCommand):
                    validate_terminal_command(command)

    def test_shell_allowlist_integration(self):
        from ryzhuk_os.tools import permitted

        self.assertEqual(permitted("git status", ["git"])[0], True)
        for command in (
            '{"command":"git status"}',
            "git " + chr(0) + "status",
            "git " + "x" * 9000,
        ):
            with self.subTest(command=repr(command[:40])):
                ok, reason = permitted(command, ["git"])
                self.assertFalse(ok)
                self.assertIn("input terminale non valido", reason)

    def test_rejects_invalid_and_unbounded_input(self):
        for command in ("", "  ", "echo " + chr(0) + " bad", "a" * 10):
            with self.subTest(command=repr(command)):
                with self.assertRaises(InvalidTerminalCommand):
                    validate_terminal_command(command, max_chars=8)
        with self.assertRaises(InvalidTerminalCommand):
            validate_terminal_command(None)
        with self.assertRaises(ValueError):
            validate_terminal_command("echo ok", max_chars=0)


if __name__ == "__main__":
    unittest.main()
