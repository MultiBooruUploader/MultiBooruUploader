"""credentials.py: the OS credential store wrapper. Uses an in-memory store only."""

import unittest
from unittest import mock

import keyring.errors
from keyring.backends import chainer, fail

import credentials
from platforms import DESTINATIONS

BLEP = next(d for d in DESTINATIONS if d.id == "blep")
AIB = next(d for d in DESTINATIONS if d.id == "aibooru")


class CredentialsTests(unittest.TestCase):
    def setUp(self):
        self.store = credentials.MemoryStore()
        credentials.use_store(self.store)

    def test_round_trip_and_entry_names(self):
        credentials.save(BLEP, "alice", "K1")
        self.assertEqual(credentials.load(BLEP), {"username": "alice", "api_key": "K1"})
        self.assertEqual(credentials.saved_username(BLEP), "alice")
        self.assertEqual(credentials.entry_name(BLEP), "blep.art")
        self.assertEqual(credentials.entry_name(AIB), "aibooru.online")
        self.assertIsNone(credentials.load(AIB))
        credentials.forget(BLEP)
        self.assertIsNone(credentials.load(BLEP))
        credentials.forget(BLEP)  # nothing saved: no error

    def test_damaged_entries_count_as_not_saved(self):
        for raw in ("not json", "[]", '{"username": "a"}', '{"api_key": ""}'):
            with self.subTest(raw=raw):
                self.store.items[(credentials.SERVICE, "blep.art")] = raw
                self.assertIsNone(credentials.load(BLEP))

    def test_store_errors_never_contain_the_key(self):
        class Broken:
            def get_password(self, *a):
                raise RuntimeError("SECRET")

            def set_password(self, *a):
                raise RuntimeError("SECRET")

            def delete_password(self, *a):
                raise RuntimeError("SECRET")

        credentials.use_store(Broken())
        for call in (lambda: credentials.load(BLEP),
                     lambda: credentials.save(BLEP, "a", "SECRET"),
                     lambda: credentials.forget(BLEP)):
            with self.assertRaises(credentials.StoreError) as cm:
                call()
            self.assertNotIn("SECRET", str(cm.exception))
        self.assertIsNone(credentials.saved_username(BLEP))

    def test_no_store_on_this_system(self):
        credentials.use_store(None)
        try:
            with mock.patch("keyring.get_keyring", return_value=fail.Keyring()):
                self.assertFalse(credentials.available())
                self.assertIsNone(credentials.saved_username(BLEP))
            with mock.patch("keyring.get_keyring", side_effect=RuntimeError):
                self.assertFalse(credentials.available())
        finally:
            credentials.use_store(self.store)

    def test_only_the_os_stores_count(self):
        def store(module, name="Keyring"):
            return type(name, (), {"__module__": module})()

        def chain(*parts):
            class Chain(chainer.ChainerBackend):
                backends = list(parts)  # noqa: RUF012  keyring reads it from the class
            return Chain()

        secure = [store("keyring.backends.Windows", "WinVaultKeyring"),
                  store("keyring.backends.macOS"),
                  store("keyring.backends.SecretService"),
                  store("keyring.backends.kwallet", "DBusKeyring"),
                  chain(store("keyring.backends.SecretService"),
                        store("keyring.backends.kwallet"))]
        unsafe = [store("keyrings.alt.file", "PlaintextKeyring"),
                  store("keyring.backends.null"),
                  store("someone.elses.backend"),
                  chain(store("keyring.backends.SecretService"),
                        store("keyrings.alt.file", "PlaintextKeyring")),
                  chain()]
        credentials.use_store(None)
        try:
            for backend in secure:
                with self.subTest(secure=type(backend).__module__),                         mock.patch("keyring.get_keyring", return_value=backend):
                    self.assertTrue(credentials.available())
            for backend in unsafe:
                with self.subTest(unsafe=type(backend).__module__),                         mock.patch("keyring.get_keyring", return_value=backend),                         mock.patch("keyring.set_password") as set_password,                         mock.patch("keyring.get_password") as get_password,                         self.assertLogs("mbu.credentials", "WARNING"):
                    credentials._refused.clear()
                    self.assertFalse(credentials.available())
                    # Nothing is written to, or read from, an unsafe store.
                    with self.assertRaises(credentials.StoreError) as cm:
                        credentials.save(BLEP, "alice", "K1")
                    self.assertEqual(str(cm.exception), credentials.NO_SECURE_STORE)
                    with self.assertRaises(credentials.StoreError):
                        credentials.load(BLEP)
                    self.assertIsNone(credentials.saved_username(BLEP))
                    set_password.assert_not_called()
                    get_password.assert_not_called()
        finally:
            credentials.use_store(self.store)

    def test_memory_store_delete_of_missing_entry(self):
        with self.assertRaises(keyring.errors.PasswordDeleteError):
            self.store.delete_password(credentials.SERVICE, "x")


if __name__ == "__main__":
    unittest.main()
