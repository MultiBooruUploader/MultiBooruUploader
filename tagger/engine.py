"""Runs the models, always in a separate limited worker process (worker.py, limits.py).

- One run at a time (a lock), and at most one model in memory: switching kinds ends the
  worker and starts a new one.
- The worker is ended after `unload_after_minutes` without a run, when it fails (crash, over
  its memory cap, a timeout), and when the app ends (the job object on Windows; elsewhere the
  worker exits when its stdin closes).
- A model that fails to load is fully hash-checked; damaged files are deleted, so the page
  offers the download again.
- The worker runs on Auto-Tag's own Python environment (runtime.py) when the app gives the
  engine one; without one (tests, a developer's own setup) on this Python.
- Messages never contain a path or an exception's text.
"""
from __future__ import annotations

import contextlib
import logging
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

from tagger import backend, limits, store
from tagger import runtime as runtime_mod
from tagger import worker as protocol  # the conversation's framing (stdlib only)
from tagger.registry import MODELS, Model
from tagger.settings import Settings

log = logging.getLogger("mbu.tagger")

WORKER = Path(__file__).resolve().parent / "worker.py"
RUN_TIMEOUT = 120.0        # seconds per image
LOAD_TIMEOUT = 300.0       # the first run also loads the model (a few seconds normally)
MAX_REPLY = 16 << 20

MSG_SYSTEM = "Auto-Tag isn't available on this kind of computer. Posting works as usual."
MSG_LIBRARIES = "Auto-Tag's libraries aren't installed yet."
MSG_INSTALLING = ("Auto-Tag's libraries are being installed. Try again when that has "
                  "finished.")
MSG_RUNTIME = ("Auto-Tag needs the Microsoft Visual C++ Redistributable, a free download "
               "from Microsoft (see README). Install it, then start the app again. Posting "
               "works as usual.")
MSG_MEMORY = ("There wasn't enough free memory to run the tagger. Close other programs and "
              "try again.")
MSG_IMAGE = "This image couldn't be read for Auto-Tag."
MSG_FAILED = "Auto-Tag failed unexpectedly. Posting still works."
MSG_NOT_INSTALLED = "The model isn't downloaded yet."
MSG_DAMAGED = "The model's files were damaged and have been removed. Download it again."
MSG_TIMEOUT = "Auto-Tag took too long and was stopped. Posting still works."


class TagError(Exception):
    """A user-facing Auto-Tag problem (the message is safe to show)."""

    def __init__(self, message: str, status: int = 500):
        super().__init__(message)
        self.status = status


def system_reason(system: str | None = None, machine: str | None = None,
                  mac_version: str | None = None, libc: tuple | None = None) -> str:
    """Why this computer can't run the engine at all ('' if it can). Mirrors the markers in
    requirements-tagger.txt. The Python version and 32/64-bit are about the Python the
    environment is built with (runtime.py), not this one: platform.machine() is the
    computer's, even under a 32-bit Python."""
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    if system == "win32":
        ok = machine in ("amd64", "x86_64", "arm64")
    elif system == "darwin":
        # ONNX Runtime's Mac wheels need macOS 14 or newer.
        # Only a version not given at all is looked up; "" means unknown (and not enough).
        if mac_version is None:
            mac_version = platform.mac_ver()[0]
        ok = machine == "arm64" and _version(mac_version) >= (14,)
    elif system.startswith("linux"):
        # The wheels are manylinux_2_28: glibc 2.28 or newer (not musl, as on Alpine).
        lib, ver = libc or platform.libc_ver()
        ok = (machine in ("x86_64", "amd64", "aarch64", "arm64") and lib == "glibc"
              and _version(ver) >= (2, 28))
    else:
        ok = False
    return "" if ok else MSG_SYSTEM


def _version(text: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in text.split(".") if x)
    except ValueError:
        return ()


def unavailable_reason(kind: str, runtime=None) -> str:
    """Why Auto-Tag can't run here ('' if it can, perhaps after installing its libraries).
    With a runtime: no suitable Python to build it with (unless it's already built). Without
    one: this Python lacks the libraries."""
    reason = system_reason()
    if reason:
        return reason
    if runtime is None:
        if backend.missing_libraries(kind):
            return MSG_LIBRARIES
        return MSG_RUNTIME if backend.windows_runtime_missing() else ""
    state = runtime.state()
    if state not in ("ready", "installing") and not runtime.python_found():
        return runtime_mod.MSG_NO_PYTHON
    site = runtime.site_packages() if state == "ready" else None
    return MSG_RUNTIME if backend.windows_runtime_missing(site) else ""


# ---------------------------------------------------------------------- the conversation
class _Worker:
    """One worker process for one model."""

    def __init__(self, proc, job, kind: str):
        self.proc, self.job, self.kind = proc, job, kind
        self.timed_out = False

    def send(self, obj: dict, payload: bytes = b"") -> None:
        self.proc.stdin.write(protocol.pack(obj, payload))
        self.proc.stdin.flush()

    def reply(self, timeout: float) -> dict | None:
        """The next reply, or None if the worker ended, broke the protocol or took too long
        (then self.timed_out is set and the worker has been stopped)."""
        box: dict = {}

        def read():
            try:
                box["reply"] = protocol.read_msg(self.proc.stdout, MAX_REPLY)
            except (EOFError, ValueError, OSError):
                pass

        t = threading.Thread(target=read, daemon=True, name="tagger-reply")
        t.start()
        t.join(timeout)
        if t.is_alive():
            self.timed_out = True
            self.stop()
            t.join(5)
            return None
        return box.get("reply")

    def stop(self) -> None:
        with contextlib.suppress(Exception):  # stopping must never fail
            if self.proc.poll() is None:
                with contextlib.suppress(OSError):
                    self.send({"op": "quit"})
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self.proc.wait(2)
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(5)
        for stream in (self.proc.stdin, self.proc.stdout):
            with contextlib.suppress(Exception):
                stream.close()
        self.job.close()


class Engine:
    def __init__(self, settings: Settings, models_root: Path, *, python: str | None = None,
                 worker_script: Path = WORKER, spawn=None, threads: int | None = None,
                 memory_cap: int = limits.MEMORY_CAP, run_timeout: float = RUN_TIMEOUT,
                 load_timeout: float = LOAD_TIMEOUT, models: dict | None = None,
                 reason=None, runtime: runtime_mod.Runtime | None = None):
        self.settings = settings
        self.root = models_root
        self.runtime = runtime
        self._python = python
        self.worker_script = worker_script
        self._spawn = spawn or limits.spawn
        self.threads = threads or limits.thread_count()
        self.memory_cap = memory_cap
        self.run_timeout = run_timeout
        self.load_timeout = load_timeout
        self.models = models or MODELS
        self._reason = reason or (lambda kind: unavailable_reason(kind, runtime))
        self._lock = threading.Lock()       # one run at a time
        self._worker: _Worker | None = None
        self._last_run = 0.0
        self._idle: threading.Timer | None = None
        self._installed: dict[str, tuple] = {}  # kind -> (files' size and time, result)

    # ------------------------------------------------------------------ state
    def busy(self) -> bool:
        return self._lock.locked()

    def loaded_kind(self) -> str | None:
        w = self._worker
        return w.kind if w is not None and w.proc.poll() is None else None

    def model(self, kind: str) -> Model:
        try:
            return self.models[kind]
        except KeyError:
            raise TagError("Unknown model kind.", 400) from None

    def reason(self, kind: str) -> str:
        return self._reason(kind)

    @property
    def python(self) -> str:
        """The worker's Python: the one given, else the environment's, else this one."""
        if self._python:
            return self._python
        return self.runtime.python() if self.runtime is not None else sys.executable

    def libraries_problem(self) -> str:
        """'' if the worker's libraries are in place, else why not (with a runtime)."""
        if self.runtime is None or self._python:
            return ""
        state = self.runtime.state()
        if state == "installing":
            return MSG_INSTALLING
        return "" if state == "ready" else MSG_LIBRARIES

    def installed(self, kind: str) -> bool:
        """store.installed, remembered until a file's size or modification time changes (it
        hashes the small files, and the page asks every second during a download)."""
        model = self.model(kind)
        d = store.model_dir(self.root, model)
        stamp = []
        for f in model.files:
            try:
                st = (d / f.name).stat()
                stamp.append((st.st_size, st.st_mtime_ns))
            except OSError:
                stamp.append(None)
        stamp = tuple(stamp)
        known = self._installed.get(kind)
        if known is None or known[0] != stamp:
            known = (stamp, store.installed(self.root, model))
            self._installed[kind] = known
        return known[1]

    # ------------------------------------------------------------------ the worker
    def _config(self, model: Model) -> dict:
        s = self.settings
        return {"kind": model.kind, "model_dir": str(store.model_dir(self.root, model)),
                "threads": self.threads, "memory_cap": self.memory_cap,
                "furry_threshold": s.furry_threshold,
                "anime_general": s.anime_general_threshold,
                "anime_character": s.anime_character_threshold,
                "exclude_tags": list(s.exclude_tags)}

    def _start(self, model: Model) -> _Worker:
        cmd = [self.python, "-I", str(self.worker_script)]
        proc, job = self._spawn(cmd, limits.worker_env(self.threads), self.memory_cap,
                                 threads=self.threads)
        worker = _Worker(proc, job, model.kind)
        try:
            worker.send(self._config(model))
        except OSError:
            worker.stop()
            raise TagError(MSG_FAILED) from None
        reply = worker.reply(self.load_timeout)
        if reply is None or "error" in reply or not reply.get("ready"):
            code = (reply or {}).get("error")
            worker.stop()
            exit_code = worker.proc.returncode
            if worker.timed_out:
                log.error("Auto-Tag: the model took too long to load")
                raise TagError(MSG_TIMEOUT)
            if code == "memory" or exit_code == limits.EXIT_OVER_MEMORY:
                raise TagError(MSG_MEMORY)
            if code == "libraries":
                raise TagError(MSG_LIBRARIES)
            log.error("Auto-Tag: the model couldn't be loaded (%s)", code or f"exit {exit_code}")
            if store.damaged_files(self.root, model):
                raise TagError(MSG_DAMAGED, 409)
            raise TagError(MSG_FAILED)
        log.info("Auto-Tag: %s loaded in %s s", model.id, reply.get("seconds"))
        return worker

    def stop_between_runs(self) -> None:
        """End the worker once no run is going (before Auto-Tag's libraries are installed:
        the worker runs on the environment's Python, which the installation replaces). A run
        that started meanwhile finishes first; new runs are refused while installing."""
        with self._lock:
            self.stop()

    def stop(self) -> None:
        """End the worker (idle, switching kinds, the app ending)."""
        w, self._worker = self._worker, None
        if w is not None:
            w.stop()

    def _arm_idle(self) -> None:
        if self._idle is not None:
            self._idle.cancel()
        minutes = self.settings.unload_after_minutes
        self._idle = threading.Timer(minutes * 60, self._unload_if_idle)
        self._idle.daemon = True
        self._idle.start()

    def _unload_if_idle(self) -> None:
        if not self._lock.acquire(blocking=False):
            return  # a run is going; it re-arms the timer when done
        try:
            if time.monotonic() - self._last_run >= self.settings.unload_after_minutes * 60 - 1:
                if self._worker is not None:
                    log.info("Auto-Tag: model unloaded after %s idle minutes",
                             self.settings.unload_after_minutes)
                self.stop()
        finally:
            self._lock.release()

    # ------------------------------------------------------------------ a run
    def tag(self, kind: str, data: bytes) -> dict:
        model = self.model(kind)
        reason = self.reason(kind)
        if reason:
            raise TagError(reason, 409)
        if not data:
            raise TagError(MSG_IMAGE, 400)
        with self._lock:
            try:
                problem = self.libraries_problem()
                if problem:
                    raise TagError(problem, 409)
                if not self.installed(kind):
                    raise TagError(MSG_NOT_INSTALLED, 409)
                if self.loaded_kind() != kind:
                    self.stop()
                    self._worker = self._start(model)
                return self._run(model, data)
            finally:
                self._last_run = time.monotonic()
                self._arm_idle()

    def _run(self, model: Model, data: bytes) -> dict:
        w = self._worker
        try:
            w.send({"op": "tag", "size": len(data)}, data)
        except OSError:
            self.stop()
            raise TagError(MSG_FAILED) from None
        reply = w.reply(self.run_timeout)
        if reply is None:
            self.stop()
            exit_code = w.proc.returncode
            if w.timed_out:
                log.error("Auto-Tag: a run took longer than %s s", int(self.run_timeout))
                raise TagError(MSG_TIMEOUT)
            if exit_code == limits.EXIT_OVER_MEMORY:
                raise TagError(MSG_MEMORY)
            log.error("Auto-Tag: the worker ended (exit %s)", exit_code)
            raise TagError(MSG_FAILED)
        code = reply.get("error")
        if code == "image":
            raise TagError(MSG_IMAGE, 400)
        if code == "memory":
            self.stop()
            raise TagError(MSG_MEMORY)
        if code or not isinstance(reply.get("tags"), list):
            log.error("Auto-Tag: a run failed (%s)", code or "bad reply")
            self.stop()
            raise TagError(MSG_FAILED)
        return {"tags": reply["tags"], "seconds": reply.get("seconds"), "model": model.name}

    # ------------------------------------------------------------------ for the page
    def status(self, downloader: store.Downloader | None = None) -> dict:
        kinds = {}
        for kind, model in self.models.items():
            reason = self.reason(kind)
            installed = self.installed(kind)
            space = ""
            if not reason and not installed:
                try:
                    store.check_space(self.root, model)
                except store.DownloadError as exc:
                    space = str(exc)
                except OSError:
                    space = ""
            kinds[kind] = {
                "available": not reason, "reason": reason,
                "model": {"name": model.name, "size": model.size},
                "installed": installed, "space": space,
                "download": downloader.status(kind) if downloader else
                {"state": "idle", "done": 0, "total": 0, "message": ""},
            }
        libraries = (self.runtime.status() if self.runtime is not None and not self._python
                     else {"state": "ready", "done": 0, "total": 0, "message": "",
                           "download_size": 0, "installed_size": 0})
        return {"kinds": kinds, "busy": self.busy(), "libraries": libraries,
                "max_new_tags": self.settings.max_new_tags}
