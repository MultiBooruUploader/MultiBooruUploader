"""Saved logins, kept in the operating system's credential store through `keyring`.

Windows Credential Manager, macOS Keychain, or the Linux
Secret Service (GNOME Keyring, KWallet). One entry per site: service "MultiBooruUploader",
entry name = the site's address (e.g. "blep.art"), value = {"username", "api_key"} as JSON.

Rules: a login is saved only when the user presses Save login (after Check login passes),
the API key is never sent back to the browser, and nothing is written anywhere else. Store
errors are reported without the key; when no store exists, saving is simply unavailable.
Only the operating systems' own stores count (SECURE_BACKENDS): anything else keyring could be
set up to use, such as a plaintext file, is treated as no store at all.
"""

from __future__ import annotations

import json
import logging
from urllib.parse import urlparse

import keyring
import keyring.errors
from keyring.backends import chainer, fail

SERVICE = "MultiBooruUploader"
log = logging.getLogger("mbu.credentials")

# The operating systems' own credential stores, by keyring module. Anything else keyring might
# use (a plaintext file from keyrings.alt, or a backend forced by PYTHON_KEYRING_BACKEND or a
# keyring config file) counts as no store, so a login is never saved somewhere unsafe.
SECURE_BACKENDS = ("keyring.backends.Windows",        # Windows Credential Manager
                   "keyring.backends.macOS",          # macOS Keychain
                   "keyring.backends.SecretService",  # GNOME Keyring and other Secret Services
                   "keyring.backends.libsecret",
                   "keyring.backends.kwallet")        # KDE Wallet
NO_SECURE_STORE = "This computer has no secure credential store, so logins can't be saved."
_refused: set[str] = set()  # store types already logged as refused


class StoreError(Exception):
    """The credential store refused or failed; the message never contains a key."""


class MemoryStore:
    """In-memory stand-in for the OS store, used by the tests and page checks."""

    def __init__(self):
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service, name):
        return self.items.get((service, name))

    def set_password(self, service, name, value):
        self.items[(service, name)] = value

    def delete_password(self, service, name):
        if self.items.pop((service, name), None) is None:
            raise keyring.errors.PasswordDeleteError(name)


_store = None  # None: the real OS store through keyring


def use_store(store) -> None:
    """Replace the store (tests only). None goes back to the real OS store."""
    global _store
    _store = store


def _is_secure(backend) -> bool:
    """True for one of the OS stores, or a chain made only of them."""
    if isinstance(backend, chainer.ChainerBackend):
        parts = list(backend.backends)
        return bool(parts) and all(_is_secure(part) for part in parts)
    module = type(backend).__module__
    return any(module == name or module.startswith(name + ".") for name in SECURE_BACKENDS)


def available() -> bool:
    """True when this system has a secure credential store keyring can use."""
    if _store is not None:
        return True
    try:
        backend = keyring.get_keyring()
    except Exception:  # noqa: BLE001  a broken keyring configuration counts as unavailable
        return False
    if isinstance(backend, fail.Keyring):
        return False
    if not _is_secure(backend):
        name = f"{type(backend).__module__}.{type(backend).__name__}"
        if name not in _refused:
            _refused.add(name)
            log.warning("Credential store %s isn't one of the OS stores; saving logins is off.",
                        name)
        return False
    return True


def _backend():
    if _store is not None:
        return _store
    if not available():
        raise StoreError(NO_SECURE_STORE)
    return keyring


def entry_name(dest) -> str:
    return urlparse(dest.base_url).netloc


def _fail(action: str, exc: Exception) -> StoreError:
    log.warning("Credential store %s failed: %s", action, type(exc).__name__)
    return StoreError(f"The credential store couldn't {action} the login "
                      f"({type(exc).__name__}).")


def load(dest) -> dict | None:
    """{"username", "api_key"} for this site, or None when nothing is saved."""
    try:
        raw = _backend().get_password(SERVICE, entry_name(dest))
    except StoreError:
        raise
    except Exception as exc:  # noqa: BLE001  each keyring backend raises its own errors
        raise _fail("read", exc) from None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("api_key"), str) \
            or not data["api_key"]:
        return None
    username = data.get("username")
    return {"username": username if isinstance(username, str) else "",
            "api_key": data["api_key"]}


def save(dest, username: str, api_key: str) -> None:
    value = json.dumps({"username": username, "api_key": api_key})
    try:
        _backend().set_password(SERVICE, entry_name(dest), value)
    except StoreError:
        raise
    except Exception as exc:  # noqa: BLE001  each keyring backend raises its own errors
        raise _fail("save", exc) from None


def forget(dest) -> None:
    try:
        _backend().delete_password(SERVICE, entry_name(dest))
    except keyring.errors.PasswordDeleteError:
        pass  # nothing was saved
    except StoreError:
        raise
    except Exception as exc:  # noqa: BLE001  each keyring backend raises its own errors
        raise _fail("remove", exc) from None


def saved_username(dest) -> str | None:
    """The saved username ("" when the site needs none), or None when nothing is saved or the
    store can't be read. For display only."""
    if not available():
        return None
    try:
        saved = load(dest)
    except StoreError:
        return None
    return None if saved is None else saved["username"]
