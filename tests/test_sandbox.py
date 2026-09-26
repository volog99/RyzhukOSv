import unittest
from unittest.mock import patch

from ryzhuk_os.sandbox import SandboxUnavailable, wrap


class TestSandboxStrict(unittest.TestCase):
    def test_lenient_wrap_degrades_to_none_without_docker(self):
        with patch("ryzhuk_os.sandbox.available", return_value=False):
            self.assertIsNone(wrap(["python", "x.py"], cwd="."))

    def test_strict_wrap_fails_closed_without_docker(self):
        with patch("ryzhuk_os.sandbox.available", return_value=False):
            with self.assertRaises(SandboxUnavailable):
                wrap(["python", "x.py"], cwd=".", strict=True)

    def test_strict_wrap_returns_the_command_with_docker(self):
        with patch("ryzhuk_os.sandbox.available", return_value=True):
            command = wrap(["python", "x.py"], cwd="/work", strict=True)
            self.assertEqual(command[0], "docker")


if __name__ == "__main__":
    unittest.main()
