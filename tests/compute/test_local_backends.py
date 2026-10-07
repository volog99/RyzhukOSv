"""Backend locali e validazione mount (Task 8).

Include il Review Focus test 3: `test_mount_rejects_symlink_escape`.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from ryzhuk_os.compute.adapters.mounts import (
    MountValidationError,
    authorize_mount,
    detect_backend,
    validate_inside,
)


class TestMountValidation(unittest.TestCase):
    def test_path_inside_root_is_allowed(self):
        path = authorize_mount(
            "/srv/data/progetto", ("/srv/data",), resolve=lambda p: p
        )
        self.assertEqual(path, "/srv/data/progetto")

    def test_parent_traversal_is_rejected(self):
        def resolver(value: str) -> str:
            # Normalizza davvero i `..`, come farebbe il filesystem.
            import posixpath

            return posixpath.normpath(value)

        with self.assertRaises(MountValidationError):
            authorize_mount("/srv/data/../segreto", ("/srv/data",), resolve=resolver)

    def test_mount_rejects_symlink_escape(self):
        # Un symlink dentro la radice che punta fuori deve essere risolto e
        # negato.
        def resolver(value: str) -> str:
            if value == "/srv/data/link":
                return "/etc/passwd"  # il link punta fuori dalla radice
            return value

        with self.assertRaises(MountValidationError):
            authorize_mount("/srv/data/link", ("/srv/data",), resolve=resolver)

    def test_validate_inside_matches_outside(self):
        # Difesa in profondità: la stessa regola vale dentro l'ambiente.
        with self.assertRaises(MountValidationError):
            validate_inside("/srv/data/../x", ("/srv/data",))


class TestBackendDetection(unittest.TestCase):
    def test_host_is_always_available(self):
        self.assertEqual(detect_backend("host", exists=lambda c: False), "available")

    def test_docker_unavailable_when_binary_missing(self):
        self.assertEqual(
            detect_backend("docker", exists=lambda c: False), "unavailable"
        )

    def test_docker_available_when_binary_present(self):
        self.assertEqual(
            detect_backend("docker", exists=lambda c: c == "docker"), "available"
        )

    def test_unknown_backend_is_unknown(self):
        self.assertEqual(detect_backend("fantasma", exists=lambda c: False), "unknown")


class TestRealSymlinkResolution(unittest.TestCase):
    def test_real_symlink_escape_is_rejected(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            root.mkdir()
            outside = Path(tmp) / "fuori"
            outside.mkdir()
            link = root / "link"
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("symlink non supportati su questo filesystem")
            with self.assertRaises(MountValidationError):
                authorize_mount(str(link), (str(root),))


if __name__ == "__main__":
    unittest.main()
