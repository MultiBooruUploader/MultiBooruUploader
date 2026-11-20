"""Downloading and checking the models.

- Only from https://huggingface.co/<repo>/resolve/<revision>/<file>; redirects are followed by
  hand and only to HTTPS addresses on huggingface.co, hf.co or their subdomains.
- No login, token or cookies; a plain User-Agent with nothing about the user.
- Each file goes to <file>.part, resuming with a Range request (the last 8 MB are fetched
  again: a crash can damage the end of a partial file). The size may never exceed the
  registry's; at the end the SHA-256 must match, the file is forced to disk, then renamed.
- Free space is checked first; one download at a time, in a background thread; Cancel stops
  it between chunks and keeps the part for resuming.
- Messages never contain a path (the models folder is under the user's profile).
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import threading
from pathlib import Path
from urllib.parse import urljoin, urlparse

from tagger.registry import ALLOWED_SUFFIXES, Model, ModelFile

log = logging.getLogger("mbu.tagger")

SMALL_FILE = 10 << 20       # small files are re-hashed whenever "installed" is checked
RESUME_ROLLBACK = 8 << 20
CHUNK = 1 << 20
TIMEOUT = (30, 30)          # seconds to connect, and between chunks
SPACE_MARGIN = 1.10
ALLOWED_HOSTS = ("huggingface.co", "hf.co")

MSG_NO_CONNECTION = "The download stopped: no connection. It continues from here the next time."
MSG_DAMAGED = "The download was damaged; try again."
MSG_CANCELLED = "Download cancelled. It continues from here the next time."
MSG_FAILED = "The download failed. Try again later."


class DownloadError(Exception):
    """A user-facing download problem (the message is safe to show)."""


class Cancelled(Exception):
    pass


def model_dir(root: Path, model: Model) -> Path:
    return root / model.id / model.revision


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def file_ok(path: Path, f: ModelFile, full: bool = False) -> bool:
    """Present with the right size; small files (or all, with full=True) also hash-checked."""
    try:
        if path.stat().st_size != f.size:
            return False
    except OSError:
        return False
    if full or f.size <= SMALL_FILE:
        return _sha256(path) == f.sha256
    return True


def installed(root: Path, model: Model) -> bool:
    d = model_dir(root, model)
    return all(file_ok(d / f.name, f) for f in model.files)


def damaged_files(root: Path, model: Model) -> list[str]:
    """Every file fully hash-checked (slow: used after a model fails to load). Damaged
    files are deleted so the next download replaces them."""
    d = model_dir(root, model)
    bad = []
    for f in model.files:
        p = d / f.name
        if p.exists() and not file_ok(p, f, full=True):
            p.unlink(missing_ok=True)
            bad.append(f.name)
    return bad


def host_ok(url: str) -> bool:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (
        host in ALLOWED_HOSTS or any(host.endswith("." + h) for h in ALLOWED_HOSTS))


def remaining_bytes(root: Path, model: Model) -> int:
    d = model_dir(root, model)
    left = 0
    for f in model.files:
        p = d / f.name
        if file_ok(p, f):
            continue
        part = p.with_name(p.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        left += f.size - max(0, min(have, f.size) - RESUME_ROLLBACK)
    return left


def free_space(path: Path) -> int:
    """Free bytes on the drive that holds path (or its nearest existing parent)."""
    p = path
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB"


def check_space(root: Path, model: Model) -> None:
    need = int(remaining_bytes(root, model) * SPACE_MARGIN)
    free = free_space(root)
    if need > free:
        raise DownloadError(f"There isn't enough free space: the download needs {_gb(need)}, "
                            f"and {_gb(free)} is free on the drive that holds the models folder.")


def _open(session, url: str, headers: dict):
    """GET with redirects followed by hand, each hop checked."""
    for _ in range(6):
        if not host_ok(url):
            raise DownloadError(MSG_FAILED)
        r = session.get(url, headers=headers, stream=True, timeout=TIMEOUT,
                        allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308):
            location = r.headers.get("Location", "")
            r.close()
            url = urljoin(url, location)
            continue
        return r
    raise DownloadError(MSG_FAILED)


def download_file(session, url: str, dest: Path, f: ModelFile, user_agent: str,
                  progress=lambda n: None, cancel: threading.Event | None = None) -> None:
    """Download one file into place, or raise DownloadError / Cancelled."""
    if not f.name.endswith(ALLOWED_SUFFIXES) or "/" in f.name or "\\" in f.name:
        raise DownloadError(MSG_FAILED)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    done = part.stat().st_size if part.exists() else 0
    if done > f.size:
        part.unlink()
        done = 0
    if done:
        done = max(0, done - RESUME_ROLLBACK)
        with open(part, "r+b") as fh:
            fh.truncate(done)
    headers = {"User-Agent": user_agent}
    if done:
        headers["Range"] = f"bytes={done}-"
    r = _open(session, url, headers)
    try:
        if r.status_code == 200 and done:
            done = 0  # the server ignored the Range: start again
            part.unlink()
        elif r.status_code == 206 and done:
            start = (r.headers.get("Content-Range", "").split(" ")[-1].split("-")[0])
            if start != str(done):
                raise DownloadError(MSG_FAILED)
        elif r.status_code not in (200, 206):
            log.info("Model download: HTTP %s", r.status_code)
            raise DownloadError(MSG_FAILED)
        progress(done)
        with open(part, "ab") as fh:
            for chunk in r.iter_content(CHUNK):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                fh.write(chunk)
                done += len(chunk)
                if done > f.size:
                    break
                progress(done)
    finally:
        r.close()
    if done != f.size or _sha256(part) != f.sha256:
        if done < f.size:
            raise DownloadError(MSG_NO_CONNECTION)  # cut short: keep the part, resume later
        part.unlink(missing_ok=True)
        raise DownloadError(MSG_DAMAGED)
    with open(part, "r+b") as fh:
        os.fsync(fh.fileno())
    os.replace(part, dest)


class Downloader:
    """One model download at a time, in a background thread."""

    def __init__(self, user_agent: str, session_factory=None):
        self.user_agent = user_agent
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._kind: str | None = None  # the kind being downloaded
        self._state: dict[str, dict] = {}

    def status(self, kind: str) -> dict:
        with self._lock:
            return dict(self._state.get(kind) or {"state": "idle", "done": 0, "total": 0,
                                                  "message": ""})

    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def running_kind(self) -> str | None:
        """The kind being downloaded now, or None."""
        return self._kind if self.busy() else None

    def start(self, model: Model, root: Path) -> bool:
        """Start in the background; False if a download is already running."""
        with self._lock:
            if self.busy():
                return False
            self._cancel = threading.Event()  # a fresh one per download
            self._kind = model.kind
            self._state[model.kind] = {"state": "running", "done": 0, "total": model.size,
                                       "message": ""}
            self._thread = threading.Thread(target=self.run, args=(model, root, self._cancel),
                                            daemon=True, name=f"download-{model.kind}")
            self._thread.start()
            return True

    def cancel(self, kind: str | None = None) -> None:
        """Cancel the running download (only if it is `kind`'s, when given)."""
        if kind is None or self.running_kind() == kind:
            self._cancel.set()

    def run(self, model: Model, root: Path, cancel: threading.Event | None = None) -> dict:
        """The whole download, in this thread (the background thread, or a test)."""
        cancel = cancel or threading.Event()
        def set_state(**kw):
            with self._lock:
                self._state.setdefault(model.kind, {"state": "running", "done": 0,
                                                    "total": model.size, "message": ""})
                self._state[model.kind].update(kw)

        set_state(state="running", done=0, total=model.size, message="")
        try:
            check_space(root, model)
            if self._session_factory is None:
                import requests
                session = requests.Session()
            else:
                session = self._session_factory()
            session.trust_env = False  # no proxy credentials or .netrc logins from the system
            d = model_dir(root, model)
            finished = 0
            for f in model.files:
                path = d / f.name
                if not file_ok(path, f):
                    download_file(session, model.url(f), path, f, self.user_agent,
                                  progress=lambda n, base=finished: set_state(done=base + n),
                                  cancel=cancel)
                finished += f.size
                set_state(done=finished)
            set_state(state="done", message="")
            log.info("Model downloaded: %s", model.id)
        except Cancelled:
            set_state(state="failed", message=MSG_CANCELLED)
        except DownloadError as exc:
            set_state(state="failed", message=str(exc))
        except OSError as exc:  # includes requests' connection errors and timeouts
            if type(exc).__module__.startswith(("requests", "urllib3")):
                set_state(state="failed", message=MSG_NO_CONNECTION)
            else:
                log.error("Model download failed: %s", type(exc).__name__)
                set_state(state="failed", message=MSG_FAILED)
        except Exception as exc:  # noqa: BLE001  (a background thread: always end in a state)
            log.error("Model download failed: %s", type(exc).__name__)
            set_state(state="failed", message=MSG_FAILED)
        return self.status(model.kind)
