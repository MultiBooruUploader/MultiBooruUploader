"""Auto-Tag's own Python environment: its libraries are installed there on first use, after
the user approves, never into the app's environment (.venv) and never by the start scripts.

- Where: <data dir>/autotag-libraries/env (paths.py), beside the models folder, never inside
  it, so removing one never removes the other. A marker file inside records what was
  installed; without it (a half-built environment) the environment doesn't count.
- Which Python: 3.11-3.14, 64-bit CPython with the GIL. The app's own Python if it
  qualifies, else an installed one (`py -3.14` ... on Windows, `python3.14` ... elsewhere),
  so an app running on Python 3.15 can still tag: the tagger talks to the app only through
  messages, so it needn't be the same Python.
- How: `python -m venv --without-pip` with that Python, then the app's own pip installs
  requirements-tagger.txt into it (`pip --python`) with every safeguard: --isolated (no pip
  settings or PIP_ variables from the computer), --require-hashes, --only-binary :all: (no
  source builds, nothing runs at install), PyPI over HTTPS only. As the user, never as
  administrator.
- When the app pins other versions (the file's requirements change; comments don't count),
  the environment is out of date and the user is asked again.
- Cancel or a failure deletes the half-built environment; the next try starts clean.
- Messages and logs never contain a path or pip's output (both can contain the user's name).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

from tagger import paths
from tagger.backend import NEEDS
from tagger.store import free_space

log = logging.getLogger("mbu.tagger")

APP_ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = APP_ROOT / "requirements-tagger.txt"
SUPPORTED = ((3, 14), (3, 13), (3, 12), (3, 11))  # best first
ENV = "env"
MARKER = "mbu-autotag.json"
FORMAT = 1
INDEX = "https://pypi.org/simple"
DOWNLOAD_SIZE = 50_000_000    # about, for the approval (onnxruntime, numpy, Pillow, libvips)
INSTALLED_SIZE = 160_000_000  # about
SPACE_NEEDED = 500_000_000    # installed size, pip's downloads and a margin
INSTALL_TIMEOUT = 30 * 60.0
PROBE_TIMEOUT = 30.0

MSG_NO_PYTHON = ("Auto-Tag needs Python 3.14 (or 3.11 to 3.13, 64-bit) on this computer. "
                 "Install it (see README), then start the app again. Posting works as usual.")
MSG_NO_CONNECTION = ("Auto-Tag's libraries couldn't be downloaded. Check the internet "
                     "connection and try again.")
MSG_DAMAGED = ("A downloaded library didn't match its expected contents, so nothing was "
               "installed. Try again later.")
MSG_NO_SPACE = ("There isn't enough free disk space for Auto-Tag's libraries (about 500 MB "
                "is needed). Free some space and try again.")
MSG_CANCELLED = "The installation was cancelled."
MSG_TIMEOUT = "The installation took too long and was stopped. Try again."
MSG_FAILED = "Auto-Tag's libraries couldn't be installed. Try again later."
MSG_UNSUPPORTED = ("Auto-Tag's libraries aren't available for this version of the operating "
                   "system. Posting works as usual.")

# Run with a candidate Python: what it is, without importing anything heavy.
PROBE = ("import importlib.util, json, struct, sys, sysconfig; print(json.dumps({"
         "'version': list(sys.version_info[:2]), 'bits': struct.calcsize('P') * 8, "
         "'impl': sys.implementation.name, "
         "'gil_disabled': bool(sysconfig.get_config_var('Py_GIL_DISABLED')), "
         "'venv': importlib.util.find_spec('venv') is not None, 'exe': sys.executable}))")
# Run with the new environment's Python: every library is there and the compiled ones load.
# ONNX Runtime is only looked for: on Windows it also needs the Visual C++ runtime, which is
# checked separately (backend.windows_runtime_missing) and isn't the environment's fault.
VERIFY = ("import importlib.util, json, sys; names = %r; "
          "missing = [n for n in names if importlib.util.find_spec(n) is None]; "
          "import numpy, PIL.Image, cffi, _libvips; print(json.dumps(missing))")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------- finding a Python
def probe(cmd: list[str]) -> dict | None:
    """What the Python started by `cmd` is, or None if it doesn't run."""
    try:
        out = subprocess.run([*cmd, "-I", "-c", PROBE], capture_output=True, text=True,
                             timeout=PROBE_TIMEOUT, check=False, creationflags=_NO_WINDOW,
                             stdin=subprocess.DEVNULL)
        info = json.loads(out.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None
    return info if isinstance(info, dict) else None


def suitable(info: dict | None) -> bool:
    return bool(info) and (info.get("impl") == "cpython" and info.get("bits") == 64
                           and not info.get("gil_disabled") and info.get("venv")
                           and tuple(info.get("version") or ()) in SUPPORTED
                           and bool(info.get("exe")))


def launcher_pythons(listing: str) -> list[str]:
    """The executables in `py -0p` output (" -V:3.14 *   C:\\...\\python.exe", or the older
    " -3.14-64   C:\\...\\python.exe")."""
    out = []
    for line in listing.splitlines():
        m = re.match(r"\s*-\S+\s+(?:\*\s+)?(\S.*\.exe)\s*$", line, re.IGNORECASE)
        if m:
            out.append(m.group(1))
    return out


def downloaded_pythons(root: Path | None = None) -> list[str]:
    """Pythons the start scripts downloaded into the per-user folder (python-download.txt),
    most recent first; half-finished downloads (".partial") are skipped."""
    base = (root or paths.data_dir()) / "python"
    exe = "python.exe" if sys.platform == "win32" else "bin/python3"
    try:
        folders = [d for d in base.iterdir() if d.is_dir() and ".partial" not in d.name]
        folders.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    except OSError:
        return []
    return [str(d / exe) for d in folders if (d / exe).is_file()]


def candidates(downloaded=downloaded_pythons) -> list[list[str]]:
    """Commands that may start a suitable Python: the app's own first, then installed ones,
    then one the start scripts downloaded (so an app on a newer Python, such as 3.15, can
    still build Auto-Tag's environment). On Windows, the Python launcher only lists what's
    installed (`py -0p`): asking it for a version (`py -3.14`) can install that version
    when PYLAUNCHER_ALLOW_INSTALL is set."""
    out = [[sys.executable]]
    launcher = shutil.which("py") if sys.platform == "win32" else None
    if launcher:
        try:
            listing = subprocess.run([launcher, "-0p"], capture_output=True, text=True,
                                     timeout=PROBE_TIMEOUT, check=False,
                                     creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            listing = ""
        out += [[exe] for exe in launcher_pythons(listing)]
    for a, b in SUPPORTED:
        exe = shutil.which(f"python{a}.{b}")
        if exe:
            out.append([exe])
    out += [[exe] for exe in downloaded()]
    return out


def find_python(cands=candidates, probe=probe) -> tuple[str, tuple[int, int]] | None:
    """(executable, version) of the Python to build the environment with: the app's own if
    it qualifies, else the newest suitable one found."""
    found = []
    for i, cmd in enumerate(cands()):
        info = probe(cmd)
        if suitable(info):
            version = tuple(info["version"])
            if i == 0:
                return info["exe"], version
            found.append((SUPPORTED.index(version), info["exe"], version))
    if not found:
        return None
    _, exe, version = min(found)
    return exe, version


# ---------------------------------------------------------------------- building it
def env_python(env: Path) -> Path:
    return env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def make_env(python: str, env: Path) -> None:
    subprocess.run([python, "-I", "-m", "venv", "--without-pip", str(env)], check=True,
                   capture_output=True, timeout=300, creationflags=_NO_WINDOW,
                   stdin=subprocess.DEVNULL)


def pip_command(target: Path, requirements: Path) -> list[str]:
    """The app's own pip, installing into `target`'s Python with every safeguard."""
    return [sys.executable, "-I", "-m", "pip", "--python", str(target), "--isolated",
            "--disable-pip-version-check", "--no-input", "install", "--require-hashes",
            "--only-binary", ":all:", "--index-url", INDEX, "--progress-bar", "off",
            "-r", str(requirements)]


_running: set = set()   # pip processes now running (ended with the app: stop_all)


def stop_all() -> None:
    """End any pip still running (the app is ending), so it doesn't go on writing into an
    environment the next start will rebuild."""
    for proc in list(_running):
        with contextlib.suppress(OSError):
            proc.kill()


def run_pip(cmd: list[str], on_line, cancel: threading.Event,
            timeout: float = INSTALL_TIMEOUT) -> tuple[int | None, str]:
    """Run pip, passing each output line to on_line. (exit code or None if stopped, the
    last lines of output for telling failures apart; never logged)."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                            errors="replace", env=env, creationflags=_NO_WINDOW)
    _running.add(proc)
    stopped = threading.Event()
    deadline = time.monotonic() + timeout

    def watch():
        while proc.poll() is None:
            if cancel.is_set() or time.monotonic() > deadline:
                stopped.set()
                with contextlib.suppress(OSError):
                    proc.kill()
                return
            time.sleep(0.2)

    threading.Thread(target=watch, daemon=True, name="pip-watch").start()
    tail: list[str] = []
    try:
        for line in proc.stdout:
            on_line(line)
            tail = [*tail[-80:], line]
        proc.wait()
    finally:
        _running.discard(proc)
    return (None if stopped.is_set() else proc.returncode), "".join(tail)


def verify_env(python: Path) -> bool:
    names = sorted({n for need in NEEDS.values() for n in need})
    try:
        out = subprocess.run([str(python), "-I", "-c", VERIFY % (names,)], capture_output=True,
                             text=True, timeout=120, check=False, creationflags=_NO_WINDOW,
                             stdin=subprocess.DEVNULL)
        return out.returncode == 0 and json.loads(out.stdout.strip().splitlines()[-1]) == []
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return False


def failure_message(output: str) -> str:
    text = output.lower()
    if "do not match the hashes" in text or "hash mismatch" in text:
        return MSG_DAMAGED
    if "no space left" in text or "errno 28" in text or "winerror 112" in text:
        return MSG_NO_SPACE
    # Offline, pip also ends with "No matching distribution", so the connection comes first.
    if re.search(r"connection|getaddrinfo|name resolution|network is unreachable|timed out|"
                 r"could not fetch url|max retries", text):
        return MSG_NO_CONNECTION
    # Online, it means no wheel fits this system (an older macOS or glibc than the wheels need).
    if "no matching distribution" in text or "could not find a version that satisfies" in text:
        return MSG_UNSUPPORTED
    return MSG_FAILED


def remove_tree(path: Path) -> None:
    """Delete a folder, retrying briefly (Windows may hold a file a moment longer)."""
    def writable(func, p, _exc):
        with contextlib.suppress(OSError):
            os.chmod(p, stat.S_IWRITE)
            func(p)
    for attempt in range(5):
        if not path.exists():
            return
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=writable)
            else:
                shutil.rmtree(path, onerror=writable)
        except OSError:
            pass
        if not path.exists():
            return
        time.sleep(0.5 * (attempt + 1))
    if path.exists():
        raise OSError("the folder couldn't be removed")


def requirements_digest(text: str) -> str:
    """What the requirements file asks for: its requirement lines and hashes, without
    comments, blank lines or line-ending differences."""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    keep = [ln for ln in lines if ln and not ln.startswith("#")]
    return hashlib.sha256("\n".join(keep).encode()).hexdigest()


def requirement_names(text: str) -> list[str]:
    names = []
    for ln in text.replace("\r\n", "\n").split("\n"):
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)==", ln.strip())
        if m and m.group(1).lower() not in names:
            names.append(m.group(1).lower())
    return names


# ---------------------------------------------------------------------- the environment
class Runtime:
    """The environment's state, and its installation in a background thread."""

    def __init__(self, root: Path, requirements: Path = REQUIREMENTS, *, finder=find_python,
                 make_env=make_env, pip=run_pip, verify=verify_env, free_space=free_space):
        self.root = root
        self.requirements = requirements
        self._finder, self._make_env, self._pip, self._verify = finder, make_env, pip, verify
        self._free_space = free_space
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._job = {"state": "idle", "done": 0, "total": 0, "message": ""}
        self._python: tuple | None = None   # cached find_python() result: (found,)
        self._python_lock = threading.Lock()
        self._digest: tuple | None = None   # (requirements file's size and time, digest)

    # ------------------------------------------------------------------ paths
    @property
    def env(self) -> Path:
        return self.root / ENV

    def python(self) -> str:
        return str(env_python(self.env))

    def site_packages(self) -> Path:
        if sys.platform == "win32":
            return self.env / "Lib" / "site-packages"
        found = sorted(self.env.glob("lib/python3.*/site-packages"))
        return found[-1] if found else self.env / "lib" / "site-packages"

    # ------------------------------------------------------------------ state
    def _requirements_text(self) -> str:
        return self.requirements.read_text(encoding="utf-8")

    def _marker(self) -> dict | None:
        try:
            data = json.loads((self.env / MARKER).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _base_python_present(self) -> bool:
        """The environment's Python, and the installed Python it was made from, still exist
        (the second can be uninstalled from under it)."""
        if not env_python(self.env).exists():
            return False
        try:
            cfg = (self.env / "pyvenv.cfg").read_text(encoding="utf-8")
        except OSError:
            return False
        m = re.search(r"^\s*home\s*=\s*(.+?)\s*$", cfg, re.MULTILINE)
        return bool(m) and Path(m.group(1)).is_dir()

    def installing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def state(self) -> str:
        """installing, ready, outdated (other versions pinned now) or missing."""
        if self.installing():
            return "installing"
        marker = self._marker()
        if marker is None or marker.get("format") != FORMAT or not self._base_python_present():
            return "missing"
        if marker.get("requirements") != self._current_digest():
            return "outdated"
        return "ready"

    def _current_digest(self) -> str:
        """The requirements file's digest, remembered until its size or time changes (the
        state is asked for several times a second while the page polls)."""
        st = self.requirements.stat()
        stamp = (st.st_size, st.st_mtime_ns)
        if self._digest is None or self._digest[0] != stamp:
            self._digest = (stamp, requirements_digest(self._requirements_text()))
        return self._digest[1]

    def python_found(self) -> bool:
        """Whether a suitable Python exists here (looked for once per app run)."""
        with self._python_lock:
            if self._python is None:
                self._python = (self._finder(),)
        return self._python[0] is not None

    def status(self) -> dict:
        with self._lock:
            job = dict(self._job)
        state = self.state()
        if state != "installing" and job["state"] == "failed":
            state_for_page = state if state == "ready" else "failed"
        else:
            state_for_page = state
        return {"state": state_for_page, "done": job["done"], "total": job["total"],
                "message": job["message"] if state_for_page == "failed" else "",
                "download_size": DOWNLOAD_SIZE, "installed_size": INSTALLED_SIZE}

    # ------------------------------------------------------------------ installing
    def check_space(self) -> str:
        """'' if there's room, else the message."""
        try:
            return "" if self._free_space(self.root) >= SPACE_NEEDED else MSG_NO_SPACE
        except OSError:
            return ""

    def start(self, before=None) -> bool:
        """Install in the background; False if an installation is already running. `before`
        is called first, in the background thread (the engine's stop: its worker runs on
        the old environment's Python)."""
        with self._lock:
            if self.installing():
                return False
            self._cancel = threading.Event()
            self._job = {"state": "running", "done": 0, "total": 0, "message": ""}
            self._thread = threading.Thread(target=self.run, args=(self._cancel, before),
                                            daemon=True, name="autotag-install")
            self._thread.start()
            return True

    def cancel(self) -> None:
        self._cancel.set()

    def _set(self, **kw) -> None:
        with self._lock:
            self._job.update(kw)

    def run(self, cancel: threading.Event | None = None, before=None) -> dict:
        """The whole installation, in this thread (the background thread, or a test)."""
        cancel = cancel or threading.Event()
        started = time.monotonic()
        text = self._requirements_text()
        total = len(requirement_names(text)) + 2  # each library, installing, checking
        self._set(state="running", done=0, total=total, message="")
        try:
            if before is not None:
                before()
            space = self.check_space()
            if space:
                raise _Failed(space)
            if not self.python_found():
                raise _Failed(MSG_NO_PYTHON)
            python, version = self._python[0]
            self.root.mkdir(parents=True, exist_ok=True)
            remove_tree(self.env)           # an old or half-built one: start clean
            if cancel.is_set():
                raise _Failed(MSG_CANCELLED)
            try:
                self._make_env(python, self.env)
            except (OSError, subprocess.SubprocessError):
                raise _Failed(MSG_FAILED) from None
            if cancel.is_set():
                raise _Failed(MSG_CANCELLED)
            seen = set()

            def on_line(line: str) -> None:
                m = re.match(r"\s*Collecting ([A-Za-z0-9._-]+)", line)
                if m:
                    seen.add(m.group(1).lower())
                    self._set(done=min(len(seen), total - 2))
                elif line.startswith("Installing collected packages"):
                    self._set(done=total - 2)

            req_copy = self.root / "requirements-tagger.txt"
            req_copy.write_text(text, encoding="utf-8")  # pip reads it here, not in the app
            try:
                code, output = self._pip(pip_command(env_python(self.env), req_copy), on_line,
                                         cancel)
            finally:
                req_copy.unlink(missing_ok=True)
            if code is None:
                raise _Failed(MSG_CANCELLED if cancel.is_set() else MSG_TIMEOUT)
            if code != 0:
                raise _Failed(failure_message(output))
            self._set(done=total - 1)
            if not self._verify(env_python(self.env)):
                raise _Failed(MSG_CANCELLED if cancel.is_set() else MSG_FAILED)
            if cancel.is_set():    # pressed while pip finished or during the check
                raise _Failed(MSG_CANCELLED)
            tmp = self.env / (MARKER + ".part")
            tmp.write_text(json.dumps({"format": FORMAT, "requirements": requirements_digest(text),
                                       "python": f"{version[0]}.{version[1]}"}), encoding="utf-8")
            os.replace(tmp, self.env / MARKER)
            self._set(state="done", done=total)
            log.info("Auto-Tag's libraries installed (Python %s.%s) in %d s", version[0],
                     version[1], time.monotonic() - started)
        except _Failed as exc:
            self._fail(str(exc))
        except Exception as exc:  # noqa: BLE001  (a background thread: always end in a state)
            log.error("Auto-Tag's libraries: installation failed (%s)", type(exc).__name__)
            self._fail(MSG_FAILED)
        with self._lock:
            return dict(self._job)

    def _fail(self, message: str) -> None:
        if message not in (MSG_CANCELLED, MSG_NO_PYTHON, MSG_NO_SPACE, MSG_UNSUPPORTED):
            log.error("Auto-Tag's libraries: installation failed (%s)",
                      {MSG_NO_CONNECTION: "no connection", MSG_DAMAGED: "hash mismatch",
                       MSG_TIMEOUT: "timeout"}.get(message, "failed"))
        with contextlib.suppress(OSError):
            remove_tree(self.env)
        self._set(state="failed", message=message)


class _Failed(Exception):
    pass
