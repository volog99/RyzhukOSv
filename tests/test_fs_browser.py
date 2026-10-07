"""Selettore di percorso (T-102, contratto `rz.api.fs_browser` 1.0): logica e rotte."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import fs_browser  # noqa: E402


def _touch(path: Path, text: str = "x") -> Path:
    path.write_text(text, encoding="utf-8")
    return path


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()


class TestNormalize(TempCase):
    def test_empty_relative_and_null_byte_are_readable_errors(self):
        for bad in ("", "   ", "relativo/percorso", "cartella", "a\x00b"):
            with self.assertRaises(fs_browser.FsError, msg=repr(bad)) as ctx:
                fs_browser.normalize(bad)
            self.assertEqual(ctx.exception.status, 400)
            self.assertTrue(str(ctx.exception))

    def test_absolute_path_is_resolved(self):
        messy = str(self.root / "a" / ".." / "b")
        self.assertEqual(fs_browser.normalize(messy), self.root / "b")

    def test_tilde_is_expanded(self):
        with mock.patch.dict(
            os.environ, {"HOME": str(self.root), "USERPROFILE": str(self.root)}
        ):
            self.assertEqual(fs_browser.normalize("~"), self.root)


class TestListDir(TempCase):
    def setUp(self):
        super().setUp()
        (self.root / "b").mkdir()
        (self.root / "A").mkdir()
        (self.root / ".nascosta").mkdir()
        (self.root / "A" / "figlio").mkdir()
        _touch(self.root / "c.GGUF")
        _touch(self.root / "d.json", "{}")
        _touch(self.root / "e.txt")
        _touch(self.root / ".h")

    def names(self, **kw):
        return [e["name"] for e in fs_browser.list_dir(str(self.root), **kw)["entries"]]

    def test_only_folders_by_default_sorted_without_case(self):
        self.assertEqual(self.names(), ["A", "b"])

    def test_files_follow_folders_and_hidden_needs_the_flag(self):
        self.assertEqual(
            self.names(files=True), ["A", "b", "c.GGUF", "d.json", "e.txt"]
        )
        self.assertEqual(
            self.names(files=True, hidden=True),
            [".nascosta", "A", "b", ".h", "c.GGUF", "d.json", "e.txt"],
        )

    def test_extension_filter_applies_to_files_only(self):
        wanted = fs_browser.parse_extensions(".gguf, json")
        self.assertEqual(wanted, (".gguf", ".json"))
        self.assertEqual(
            self.names(files=True, extensions=wanted), ["A", "b", "c.GGUF", "d.json"]
        )

    def test_entry_shape_children_count_and_no_content(self):
        result = fs_browser.list_dir(str(self.root), files=True)
        by_name = {e["name"]: e for e in result["entries"]}
        self.assertEqual(by_name["A"]["kind"], "dir")
        self.assertEqual(by_name["A"]["items"], 1)
        self.assertEqual(by_name["c.GGUF"]["kind"], "file")
        self.assertEqual(by_name["d.json"]["size"], 2)
        self.assertNotIn("items", by_name["d.json"])
        self.assertRegex(by_name["A"]["modified"], r"^\d{4}-\d\d-\d\dT")
        self.assertFalse(any("content" in e or "text" in e for e in result["entries"]))
        self.assertEqual(result["path"], str(self.root))
        self.assertEqual(result["parent"], str(self.root.parent))
        self.assertEqual(
            result["crumbs"][-1], {"name": self.root.name, "path": str(self.root)}
        )
        self.assertFalse(result["truncated"])

    def test_truncated_over_the_cap(self):
        with mock.patch.object(fs_browser, "MAX_ENTRIES", 3):
            result = fs_browser.list_dir(str(self.root), files=True)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["entries"]), 3)

    def test_root_has_no_parent(self):
        self.assertIsNone(fs_browser.list_dir(str(Path(self.root.anchor)))["parent"])

    def test_missing_and_file_paths_are_errors(self):
        with self.assertRaises(fs_browser.FsError) as missing:
            fs_browser.list_dir(str(self.root / "non-c-e"))
        self.assertIn("non esiste", str(missing.exception))
        with self.assertRaises(fs_browser.FsError) as file_error:
            fs_browser.list_dir(str(self.root / "e.txt"))
        self.assertIn("serve una cartella", str(file_error.exception))

    def test_symlink_loop_is_listed_but_not_followed(self):
        link = self.root / "anello"
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("link simbolici non disponibili")
        by_name = {e["name"]: e for e in fs_browser.list_dir(str(self.root))["entries"]}
        self.assertEqual(by_name["anello"]["kind"], "dir")
        self.assertNotIn("items", by_name["anello"])


class TestCheck(TempCase):
    def test_existing_writable_folder_with_git_branch(self):
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)
        _touch(repo / ".git" / "HEAD", "ref: refs/heads/main\n")
        (repo / "sotto").mkdir()
        result = fs_browser.check(str(repo / "sotto"), "dir", [self.root])
        self.assertTrue(result["ok"])
        self.assertEqual(result["git"], {"branch": "main"})
        self.assertTrue(result["inside_authorized"])
        self.assertEqual(result["message"], "esiste · scrivibile · git main")

    def test_worktree_git_file_and_detached_head(self):
        real = self.root / "gitdir"
        real.mkdir()
        _touch(real / "HEAD", "0123456789abcdef\n")
        tree = self.root / "wt"
        tree.mkdir()
        _touch(tree / ".git", f"gitdir: {real}\n")
        self.assertEqual(
            fs_browser.check(str(tree))["git"], {"branch": "(scollegato 0123456)"}
        )

    def test_missing_path_is_not_an_error(self):
        result = fs_browser.check(str(self.root / "nuova"), "dir", [self.root])
        self.assertFalse(result["exists"])
        self.assertIsNone(result["kind"])
        self.assertEqual(result["message"], "non esiste ancora")
        self.assertTrue(result["writable"])  # il genitore si puo' scrivere

    def test_missing_parent_too(self):
        result = fs_browser.check(str(self.root / "x" / "y"))
        self.assertIn("manca anche la cartella superiore", result["message"])

    def test_kind_mismatch_messages(self):
        _touch(self.root / "f.txt")
        as_dir = fs_browser.check(str(self.root / "f.txt"), "dir")
        self.assertEqual(as_dir["message"], "è un file, serve una cartella")
        self.assertFalse(as_dir["ok"])
        as_file = fs_browser.check(str(self.root), "file")
        self.assertEqual(as_file["message"], "è una cartella, serve un file")
        self.assertTrue(fs_browser.check(str(self.root / "f.txt"), "file")["ok"])

    def test_outside_the_authorized_perimeter(self):
        other = self.root / "altra"
        other.mkdir()
        allowed = self.root / "permessa"
        allowed.mkdir()
        result = fs_browser.check(str(other), "dir", [allowed])
        self.assertFalse(result["inside_authorized"])
        self.assertIn("fuori dalle cartelle autorizzate", result["message"])
        self.assertTrue(
            fs_browser.check(str(allowed), "dir", [allowed])["inside_authorized"]
        )
        # una cartella con lo stesso prefisso di nome non e' «dentro»
        sibling = self.root / "permessa2"
        sibling.mkdir()
        self.assertFalse(
            fs_browser.check(str(sibling), "dir", [allowed])["inside_authorized"]
        )

    def test_bad_input_raises(self):
        for bad in ("", "relativo"):
            with self.assertRaises(fs_browser.FsError):
                fs_browser.check(bad)


class TestMakeDir(TempCase):
    def test_creates_one_folder(self):
        result = fs_browser.make_dir(str(self.root / "nuova"))
        self.assertTrue(result["created"])
        self.assertTrue((self.root / "nuova").is_dir())

    def test_existing_is_409(self):
        (self.root / "c").mkdir()
        with self.assertRaises(fs_browser.FsError) as ctx:
            fs_browser.make_dir(str(self.root / "c"))
        self.assertEqual(ctx.exception.status, 409)

    def test_missing_parent_is_400_and_creates_nothing(self):
        with self.assertRaises(fs_browser.FsError) as ctx:
            fs_browser.make_dir(str(self.root / "no" / "sotto"))
        self.assertEqual(ctx.exception.status, 400)
        self.assertFalse((self.root / "no").exists())

    def test_relative_and_empty_are_400(self):
        for bad in ("", "rel"):
            with self.assertRaises(fs_browser.FsError) as ctx:
                fs_browser.make_dir(bad)
            self.assertEqual(ctx.exception.status, 400)


class TestPlaces(TempCase):
    def test_existing_folders_only_with_alternative_names(self):
        home = self.root / "home"
        for name in ("Desktop", "Documents", "Downloads"):
            (home / name).mkdir(parents=True)
        proj = self.root / "proj"
        proj.mkdir()
        recents = fs_browser.Recents()
        result = fs_browser.places(
            [("Progetto", proj), ("Manca", self.root / "manca"), ("Doppio", proj)],
            recents,
            home=home,
        )["places"]
        labels = [p["label"] for p in result if p["group"] in ("progetti", "utente")]
        self.assertEqual(
            labels, ["Progetto", "Home", "Desktop", "Documenti", "Download"]
        )
        self.assertTrue(any(p["group"] == "unita" for p in result))
        self.assertTrue(all(Path(p["path"]).is_dir() for p in result))

    def test_recents_keep_eight_most_recent_without_duplicates(self):
        recents = fs_browser.Recents()
        folders = []
        for index in range(10):
            folder = self.root / f"r{index}"
            folder.mkdir()
            folders.append(folder)
            recents.add(folder)
        recents.add(folders[5])
        items = recents.items()
        self.assertEqual(len(items), 8)
        self.assertEqual(items[0], str(folders[5]))
        self.assertEqual(len(set(items)), 8)
        listed = fs_browser.places([], recents, home=self.root)["places"]
        self.assertEqual(len([p for p in listed if p["group"] == "recenti"]), 8)


class TestFsRoutes(ServerCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        fs_browser.RECENTS.clear()

    def q(self, route: str, **params) -> str:
        return route + "?" + "&".join(f"{k}={quote(str(v))}" for k, v in params.items())

    def staff_token(self) -> str:
        self.call(
            "POST",
            "/api/users",
            {"username": "staff_fs", "password": "pw", "role": "operator"},
        )
        status, body = self.call(
            "POST",
            "/api/login",
            {"username": "staff_fs", "password": "pw"},
            token=False,
        )
        self.assertEqual(status, 200)
        return body["token"]

    def test_places_lists_project_folders(self):
        status, body = self.call("GET", "/api/fs/places")
        self.assertEqual(status, 200)
        groups = {p["group"] for p in body["places"]}
        self.assertTrue({"progetti", "unita"} <= groups)
        self.assertIn(str(self.server_module.ROOT), [p["path"] for p in body["places"]])

    def test_list_valid_and_errors(self):
        (self.root / "sub").mkdir()
        _touch(self.root / "m.gguf")
        _touch(self.root / "n.txt")
        status, body = self.call(
            "GET", self.q("/api/fs/list", path=self.root, files=1, ext=".gguf")
        )
        self.assertEqual(status, 200)
        self.assertEqual([e["name"] for e in body["entries"]], ["sub", "m.gguf"])
        for params in (
            {"path": ""},
            {"path": "relativo"},
            {"path": self.root / "manca"},
        ):
            status, body = self.call("GET", self.q("/api/fs/list", **params))
            self.assertEqual(status, 400, params)
            self.assertTrue(body["error"])
        status, _ = self.call("GET", "/api/fs/list")
        self.assertEqual(status, 400)

    def test_check_inside_and_outside_the_perimeter(self):
        inside = self.server_module.ROOT / "tests"
        status, body = self.call("GET", self.q("/api/fs/check", path=inside))
        self.assertEqual(status, 200)
        self.assertTrue(body["inside_authorized"])
        status, body = self.call("GET", self.q("/api/fs/check", path=self.root))
        self.assertFalse(body["inside_authorized"])
        self.assertTrue(body["exists"])
        status, body = self.call(
            "GET", self.q("/api/fs/check", path=self.root / "nuova")
        )
        self.assertEqual(body["message"], "non esiste ancora")
        status, body = self.call("GET", self.q("/api/fs/check", path=""))
        self.assertEqual(status, 400)

    def test_project_setting_widens_the_perimeter(self):
        self.call(
            "POST",
            "/api/settings",
            {"key": "cartella_progetto", "value": str(self.root)},
        )
        try:
            status, body = self.call("GET", self.q("/api/fs/check", path=self.root))
            self.assertTrue(body["inside_authorized"])
        finally:
            self.call(
                "POST", "/api/settings", {"key": "cartella_progetto", "value": ""}
            )

    def test_check_feeds_the_recents(self):
        self.call("GET", self.q("/api/fs/check", path=self.root))
        _, body = self.call("GET", "/api/fs/places")
        recent = [p["path"] for p in body["places"] if p["group"] == "recenti"]
        self.assertEqual(recent, [str(self.root)])

    def test_mkdir_creates_conflicts_and_audits(self):
        target = self.root / "creata"
        status, body = self.call("POST", "/api/fs/mkdir", {"path": str(target)})
        self.assertEqual(status, 200)
        self.assertTrue(target.is_dir())
        status, body = self.call("POST", "/api/fs/mkdir", {"path": str(target)})
        self.assertEqual(status, 409)
        self.assertTrue(body["error"])
        status, _ = self.call(
            "POST", "/api/fs/mkdir", {"path": str(self.root / "x" / "y")}
        )
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/fs/mkdir", {"path": "rel"})
        self.assertEqual(status, 400)
        rows = self.server_module.STORE.audit(50, "cartella")
        self.assertTrue(any(str(target) in r["detail"] for r in rows))

    def test_no_token_no_access(self):
        probe = self.q("/api/fs/list", path=self.root)
        for method, route in (
            ("GET", "/api/fs/places"),
            ("GET", probe),
            ("GET", self.q("/api/fs/check", path=self.root)),
            ("POST", "/api/fs/mkdir"),
        ):
            payload = {"path": str(self.root / "no")} if method == "POST" else None
            status, _ = self.call(method, route, payload, token=False)
            self.assertEqual(status, 403, route)
        self.assertFalse((self.root / "no").exists())

    def test_staff_user_is_refused(self):
        token = self.staff_token()
        for method, route in (
            ("GET", "/api/fs/places"),
            ("GET", self.q("/api/fs/list", path=self.root)),
            ("GET", self.q("/api/fs/check", path=self.root)),
            ("POST", "/api/fs/mkdir"),
        ):
            payload = {"path": str(self.root / "staff")} if method == "POST" else None
            status, body = self.call(method, route, payload, token=token)
            self.assertEqual(status, 403, route)
            self.assertIn("proprietario", body["error"])
        self.assertFalse((self.root / "staff").exists())


if __name__ == "__main__":
    unittest.main()
