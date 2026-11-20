"""Auto-Tag's own environment (tagger/runtime.py), with a fake pip and fake Pythons; one test
builds a real (empty) environment with this Python, offline."""
import json
import logging
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tagger import runtime

REQS = """# a comment
onnxruntime==1.32.0 ; python_version < "3.15" \\
    --hash=sha256:aaaa
numpy==2.5.5 ; python_version >= "3.12" \\
    --hash=sha256:bbbb
numpy==2.4.6 ; python_version < "3.12" \\
    --hash=sha256:cccc
"""


def setUpModule():
    logging.getLogger("mbu.tagger").setLevel(logging.CRITICAL)


def tearDownModule():
    logging.getLogger("mbu.tagger").setLevel(logging.NOTSET)


class FakePip:
    """Writes lines like pip's, then ends with `code` (None: as if stopped)."""

    def __init__(self, code=0, lines=None, wait=None):
        self.code = code
        self.lines = lines if lines is not None else [
            "Collecting onnxruntime==1.32.0\n", "Collecting numpy==2.5.5\n",
            "Installing collected packages: numpy, onnxruntime\n",
            "Successfully installed numpy-2.5.5 onnxruntime-1.32.0\n"]
        self.wait = wait
        self.cmds = []

    def __call__(self, cmd, on_line, cancel):
        self.cmds.append(cmd)
        for line in self.lines:
            on_line(line)
        if self.wait is not None:
            self.wait.set()
            cancel.wait(5)
            return None, ""
        return self.code, "".join(self.lines)


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.reqs = self.tmp / "requirements-tagger.txt"
        self.reqs.write_text(REQS, encoding="utf-8")
        self.base = self.tmp / "base-python"   # the installed Python the env is made from
        self.base.mkdir()
        self.made = []

    def tearDown(self):
        self._tmp.cleanup()

    def fake_make_env(self, python, env):
        self.made.append(python)
        p = runtime.env_python(env)
        p.parent.mkdir(parents=True)
        p.write_bytes(b"")
        (env / "pyvenv.cfg").write_text(f"home = {self.base}\n", encoding="utf-8")

    def make(self, pip=None, verify=True, python=("py314", (3, 14)), free=10**12):
        return runtime.Runtime(self.tmp / "libs", self.reqs, finder=lambda: python,
                               make_env=self.fake_make_env, pip=pip or FakePip(),
                               verify=lambda p: verify, free_space=lambda p: free)

    def test_install_and_state(self):
        rt = self.make()
        self.assertEqual(rt.state(), "missing")
        result = rt.run()
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["done"], result["total"])
        self.assertEqual(rt.state(), "ready")
        self.assertEqual(self.made, ["py314"])
        marker = json.loads((rt.env / runtime.MARKER).read_text(encoding="utf-8"))
        self.assertEqual(marker["python"], "3.14")
        self.assertEqual(rt.status()["state"], "ready")
        self.assertFalse((rt.root / "requirements-tagger.txt").exists())  # its copy removed

    def test_pip_gets_every_safeguard(self):
        pip = FakePip()
        rt = self.make(pip=pip)
        rt.run()
        cmd = pip.cmds[0]
        self.assertEqual(cmd[:4], [sys.executable, "-I", "-m", "pip"])
        self.assertEqual(cmd[cmd.index("--python") + 1], str(runtime.env_python(rt.env)))
        for flag in ("--isolated", "--require-hashes", "--no-input"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--only-binary") + 1], ":all:")
        self.assertEqual(cmd[cmd.index("--index-url") + 1], "https://pypi.org/simple")
        # pip reads a copy made at the start, so the digest is of exactly what it installed.
        self.assertEqual(Path(cmd[cmd.index("-r") + 1]).parent, rt.root)

    def test_progress_counts_libraries(self):
        seen = []
        rt = self.make()
        real_set = rt._set
        rt._set = lambda **kw: (seen.append(kw.get("done")), real_set(**kw))
        rt.run()
        total = len(runtime.requirement_names(REQS)) + 2  # onnxruntime, numpy, +2
        self.assertEqual(total, 4)
        self.assertEqual([d for d in seen if d is not None], [0, 1, 2, 2, 3, 4])

    def test_outdated_when_the_pins_change_but_not_comments(self):
        rt = self.make()
        rt.run()
        self.reqs.write_text("# another comment\r\n" + REQS.replace("\n", "\r\n"),
                             encoding="utf-8")
        self.assertEqual(rt.state(), "ready")
        self.reqs.write_text(REQS.replace("2.5.5", "2.5.6"), encoding="utf-8")
        self.assertEqual(rt.state(), "outdated")
        rt.run()  # reinstalls from scratch
        self.assertEqual(rt.state(), "ready")
        self.assertEqual(len(self.made), 2)

    def test_missing_when_its_python_is_gone(self):
        rt = self.make()
        rt.run()
        self.base.rmdir()  # the Python it was made from was uninstalled
        self.assertEqual(rt.state(), "missing")

    def test_half_built_does_not_count(self):
        rt = self.make()
        self.fake_make_env("py", rt.env)  # an environment, but no marker
        self.assertEqual(rt.state(), "missing")
        (rt.env / runtime.MARKER).write_text("not json", encoding="utf-8")
        self.assertEqual(rt.state(), "missing")

    def check_failure(self, rt, message):
        result = rt.run()
        self.assertEqual((result["state"], result["message"]), ("failed", message))
        self.assertFalse(rt.env.exists())  # nothing half-built is left
        status = rt.status()
        self.assertEqual((status["state"], status["message"]), ("failed", message))
        return status

    def test_failures_are_told_apart_and_cleaned_up(self):
        cases = [
            ("ERROR: Could not fetch URL https://pypi.org/simple/numpy/: connection error",
             runtime.MSG_NO_CONNECTION),
            ("ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.",
             runtime.MSG_DAMAGED),
            ("OSError: [Errno 28] No space left on device", runtime.MSG_NO_SPACE),
            ("ERROR: something else", runtime.MSG_FAILED),
        ]
        for line, message in cases:
            with self.subTest(message=message):
                self.check_failure(self.make(pip=FakePip(code=1, lines=[line + "\n"])), message)

    def test_a_failure_shows_no_path_or_pip_output(self):
        line = f"ERROR: Could not install packages: [Errno 13] {self.tmp}\\secret.txt\n"
        status = self.check_failure(self.make(pip=FakePip(code=1, lines=[line])),
                                    runtime.MSG_FAILED)
        self.assertNotIn(str(self.tmp), json.dumps(status))

    def test_cancel_after_pip_finished_counts(self):
        def pip(cmd, on_line, cancel):
            cancel.set()        # Cancel pressed just as pip finished
            return 0, ""
        cancel = threading.Event()
        rt = self.make(pip=pip)
        result = rt.run(cancel)
        self.assertEqual((result["state"], result["message"]), ("failed", runtime.MSG_CANCELLED))
        self.assertFalse(rt.env.exists())
        self.assertNotEqual(rt.state(), "ready")

    def test_requirements_digest_is_remembered(self):
        rt = self.make()
        rt.run()
        self.assertEqual(rt.state(), "ready")
        with mock.patch.object(runtime, "requirements_digest",
                               wraps=runtime.requirements_digest) as digest:
            for _ in range(5):
                self.assertEqual(rt.state(), "ready")
            self.assertEqual(digest.call_count, 0)  # remembered
            self.reqs.write_text(REQS + "\n", encoding="utf-8")  # changed: computed again
            self.assertEqual(rt.state(), "ready")
            self.assertEqual(digest.call_count, 1)

    def test_verify_failure(self):
        self.check_failure(self.make(verify=False), runtime.MSG_FAILED)

    def test_no_python_and_no_space(self):
        self.check_failure(self.make(python=None), runtime.MSG_NO_PYTHON)
        rt = self.make(free=1)
        self.assertEqual(rt.check_space(), runtime.MSG_NO_SPACE)
        self.check_failure(rt, runtime.MSG_NO_SPACE)

    def test_cancel(self):
        started = threading.Event()
        rt = self.make(pip=FakePip(wait=started))
        self.assertTrue(rt.start())
        self.assertFalse(rt.start())  # one at a time
        self.assertTrue(started.wait(5))
        self.assertEqual(rt.state(), "installing")
        self.assertEqual(rt.status()["state"], "installing")
        rt.cancel()
        rt._thread.join(5)
        status = rt.status()
        self.assertEqual((status["state"], status["message"]), ("failed", runtime.MSG_CANCELLED))
        self.assertFalse(rt.env.exists())

    def test_before_runs_first(self):
        calls = []
        rt = self.make(pip=lambda cmd, on_line, cancel: (calls.append("pip"), (0, ""))[1])
        rt.run(before=lambda: calls.append("stop the engine"))
        self.assertEqual(calls, ["stop the engine", "pip"])

    def test_python_is_looked_for_once(self):
        calls = []
        rt = runtime.Runtime(self.tmp / "libs", self.reqs,
                             finder=lambda: calls.append(1))
        self.assertFalse(rt.python_found())
        self.assertFalse(rt.python_found())
        self.assertEqual(calls, [1])


class FindPythonTest(unittest.TestCase):
    @staticmethod
    def info(version, exe, **kw):
        return dict({"version": list(version), "bits": 64, "impl": "cpython",
                     "gil_disabled": False, "venv": True, "exe": exe}, **kw)

    def find(self, infos):
        cmds = [[name] for name in infos]
        return runtime.find_python(cands=lambda: cmds, probe=lambda cmd: infos[cmd[0]])

    def test_the_apps_own_python_first(self):
        self.assertEqual(self.find({"app": self.info((3, 12), "A"),
                                    "py314": self.info((3, 14), "B")}), ("A", (3, 12)))

    def test_else_the_newest_suitable(self):
        found = self.find({
            "app": self.info((3, 15), "app315"),            # too new for ONNX Runtime
            "a": self.info((3, 12), "a312"),
            "b": self.info((3, 14), "b314", bits=32),       # 32-bit
            "c": self.info((3, 14), "c314t", gil_disabled=True),
            "d": self.info((3, 13), "d313", venv=False),    # no venv module
            "e": self.info((3, 13), "e313", impl="pypy"),
            "f": None,                                      # doesn't run
            "g": self.info((3, 13), "g313"),
        })
        self.assertEqual(found, ("g313", (3, 13)))

    def test_none(self):
        self.assertIsNone(self.find({"app": self.info((3, 15), "x"), "y": None}))

    def test_probe_this_python(self):
        info = runtime.probe([sys.executable])
        self.assertEqual(tuple(info["version"]), tuple(sys.version_info[:2]))
        self.assertEqual(info["impl"], sys.implementation.name)
        self.assertEqual(runtime.probe(["no-such-python-here"]), None)

    def test_candidates_start_with_this_python(self):
        self.assertEqual(runtime.candidates()[0], [sys.executable])


class StopAllTest(unittest.TestCase):
    def test_pip_ends_with_the_app(self):
        cancel = threading.Event()
        box = {}
        code = "import time\nprint('Collecting x', flush=True)\ntime.sleep(30)"
        t = threading.Thread(target=lambda: box.update(r=runtime.run_pip(
            [sys.executable, "-c", code], lambda line: None, cancel, timeout=60)))
        t.start()
        deadline = time.monotonic() + 10
        while not runtime._running and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(runtime._running)
        runtime.stop_all()
        t.join(10)
        self.assertFalse(t.is_alive())
        self.assertFalse(runtime._running)
        self.assertNotEqual(box["r"][0], 0)


class HelpersTest(unittest.TestCase):
    def test_launcher_listing(self):
        listing = (" -V:3.14 *        C:\\Py\\Python314\\python.exe\n"
                   " -V:3.14t         C:\\Py\\Python314\\python3.14t.exe\n"
                   " -V:3.10          C:\\Program Files\\Python310\\python.exe\n"
                   " -3.12-64 *       C:\\Old\\Python312\\python.exe\n"
                   "Installed Pythons found by py Launcher for Windows\n")
        self.assertEqual(runtime.launcher_pythons(listing),
                         ["C:\\Py\\Python314\\python.exe", "C:\\Py\\Python314\\python3.14t.exe",
                          "C:\\Program Files\\Python310\\python.exe", "C:\\Old\\Python312\\python.exe"])

    def test_candidates_never_ask_the_launcher_for_a_version(self):
        with mock.patch.object(runtime.sys, "platform", "win32"), \
                mock.patch.object(runtime.shutil, "which",
                                  side_effect=lambda n: "C:\\Windows\\py.exe" if n == "py" else None), \
                mock.patch.object(runtime.subprocess, "run") as run:
            run.return_value.stdout = " -V:3.13          C:\\P\\python.exe\n"
            cands = runtime.candidates(downloaded=list)
        self.assertEqual(run.call_args[0][0], ["C:\\Windows\\py.exe", "-0p"])
        self.assertEqual(cands, [[sys.executable], ["C:\\P\\python.exe"]])

    def test_downloaded_pythons_come_last(self):
        exe = "python.exe" if sys.platform == "win32" else "bin/python3"
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "python"
            for name in ("old", "new", "new.partial-123", "empty"):
                (base / name).mkdir(parents=True)
            for name in ("old", "new", "new.partial-123"):
                (base / name / exe).parent.mkdir(parents=True, exist_ok=True)
                (base / name / exe).write_bytes(b"")
            os.utime(base / "old", (1, 1))
            found = runtime.downloaded_pythons(Path(d))
            self.assertEqual(found, [str(base / "new" / exe), str(base / "old" / exe)])
            self.assertEqual(runtime.downloaded_pythons(Path(d) / "missing"), [])
            with mock.patch.object(runtime.shutil, "which", return_value=None):
                cands = runtime.candidates(downloaded=lambda: found)
            self.assertEqual(cands, [[sys.executable]] + [[f] for f in found])

    def test_offline_versus_unsupported(self):
        offline = ("WARNING: Retrying (Retry(total=4)) after connection broken by "
                   "'NewConnectionError'\nERROR: Could not find a version that satisfies the "
                   "requirement onnxruntime==1.32.0 (from versions: none)\nERROR: No matching "
                   "distribution found for onnxruntime==1.32.0\n")
        self.assertEqual(runtime.failure_message(offline), runtime.MSG_NO_CONNECTION)
        online = offline.split("\n", 1)[1]  # no wheel for this macOS or glibc
        self.assertEqual(runtime.failure_message(online), runtime.MSG_UNSUPPORTED)

    def test_digest_ignores_comments_and_line_endings(self):
        d = runtime.requirements_digest(REQS)
        self.assertEqual(runtime.requirements_digest("# x\n\n" + REQS.replace("\n", "\r\n")), d)
        self.assertNotEqual(runtime.requirements_digest(REQS.replace("aaaa", "aaab")), d)

    def test_names(self):
        self.assertEqual(runtime.requirement_names(REQS), ["onnxruntime", "numpy"])
        text = (Path(runtime.__file__).resolve().parent.parent / "requirements-tagger.txt"
                ).read_text(encoding="utf-8")
        self.assertEqual(len(runtime.requirement_names(text)), 9)  # numpy has two lines

    def test_remove_tree(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x" / "y"
            p.mkdir(parents=True)
            (p / "f").write_text("1")
            (p / "f").chmod(0o444)
            runtime.remove_tree(Path(d) / "x")
            self.assertFalse((Path(d) / "x").exists())
            runtime.remove_tree(Path(d) / "x")  # already gone: fine


class RealEnvironmentTest(unittest.TestCase):
    """venv --without-pip with this Python (offline, a few seconds), and the state checks on
    a real environment's layout."""

    def test_build_an_empty_environment(self):
        if not runtime.suitable(runtime.probe([sys.executable])):
            self.skipTest("this Python can't build Auto-Tag's environment")
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / "env"
            runtime.make_env(sys.executable, env)
            self.assertTrue(runtime.env_python(env).exists())
            info = runtime.probe([str(runtime.env_python(env))])
            self.assertEqual(tuple(info["version"]), tuple(sys.version_info[:2]))
            rt = runtime.Runtime(Path(d))
            self.assertTrue(rt._base_python_present())
            self.assertEqual(rt.state(), "missing")  # no marker: never counts as installed
            self.assertFalse(runtime.verify_env(runtime.env_python(env)))  # nothing installed


if __name__ == "__main__":
    unittest.main()
