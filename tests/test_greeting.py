import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.greeting import DEFAULT_GREETING, greeting, set_greeting
from ryzhuk_os.store import Store


def _store() -> Store:
    return Store(Path(tempfile.mkdtemp()) / "hub.sqlite3")


class TestGreeting(unittest.TestCase):
    def test_without_a_setting_the_default_is_used(self):
        store = _store()
        self.assertEqual(greeting(store), DEFAULT_GREETING)
        store.close()

    def test_a_custom_greeting_is_returned(self):
        store = _store()
        set_greeting(store, "Buongiorno, sono qui per aiutarti")
        self.assertEqual(greeting(store), "Buongiorno, sono qui per aiutarti")
        store.close()

    def test_an_empty_greeting_returns_to_default(self):
        store = _store()
        set_greeting(store, "Salve")
        set_greeting(store, "   ")
        self.assertEqual(greeting(store), DEFAULT_GREETING)
        store.close()

    def test_the_greeting_survives_a_restart(self):
        store = _store()
        set_greeting(store, "Ciao di nuovo")
        path = store.path
        store.close()
        reopened = Store(path)
        self.assertEqual(greeting(reopened), "Ciao di nuovo")
        reopened.close()


if __name__ == "__main__":
    unittest.main()
