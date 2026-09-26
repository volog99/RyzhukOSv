import gc
import sqlite3
import tempfile
import unittest
import warnings
from pathlib import Path

from ryzhuk_os.store import Store


class TestStoreLifecycle(unittest.TestCase):
    def path(self) -> Path:
        return Path(tempfile.mkdtemp()) / "hub.sqlite3"

    def test_context_manager_closes_the_connection(self):
        with Store(self.path()) as store:
            self.assertFalse(store.closed)
            store.all_settings()
        self.assertTrue(store.closed)
        with self.assertRaises(sqlite3.ProgrammingError):
            store._db.execute("SELECT 1")

    def test_close_is_idempotent(self):
        store = Store(self.path())
        store.close()
        store.close()
        self.assertTrue(store.closed)

    def test_garbage_collection_does_not_emit_resource_warning(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            store = Store(self.path())
            store.all_settings()
            del store
            gc.collect()
        leaked = [w for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(leaked, [])
