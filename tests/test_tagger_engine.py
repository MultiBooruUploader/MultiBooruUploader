"""Auto-Tag: scores -> tags, image preparation, the worker's limits, the engine (with a
stand-in worker process) and the routes. No real models and no network."""

import hashlib
import importlib.util
import io
import itertools
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from tagger import engine, limits, postprocess, store, worker
from tagger.registry import Model, ModelFile
from tagger.settings import Settings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FAKE_WORKER = HERE / "fake_worker.py"
# pyvips's Python code ships in tagger/vendor; _libvips is its compiled half (pyvips-binary).
HAVE_IMAGING = all(importlib.util.find_spec(n) for n in ("numpy", "PIL", "_libvips"))
HAVE_ORT = importlib.util.find_spec("onnxruntime") is not None


# ---------------------------------------------------------------------- postprocess
def hydra_meta():
    # a -> b -> c (a chain), d alone, plus a rating, a meta tag and a never-chosen tag.
    return {"tags": [
        {"name": "a", "category": "general", "threshold": 0.5, "implies": ["b"]},
        {"name": "b", "category": "species", "threshold": 0.9, "implies": ["c"]},
        {"name": "c", "category": "general", "threshold": 0.9, "implies": []},
        {"name": "d", "category": "character", "threshold": 0.2, "implies": []},
        {"name": "explicit", "category": "general", "threshold": 0.1, "implies": []},
        {"name": "hi_res", "category": "meta", "threshold": 0.1, "implies": []},
        {"name": "never", "category": "general", "threshold": None, "implies": []},
    ]}


class HydraTagsTest(unittest.TestCase):
    def setUp(self):
        self.tags = postprocess.HydraTags(hydra_meta())

    def names(self, result):
        return [t["name"] for t in result]

    def test_calibrated_with_implications_through_chains(self):
        probs = [0.6, 0.1, 0.05, 0.3, 0.99, 0.99, 0.99]
        result = self.tags.choose(probs)
        # b and c come from a, with a's score; ratings, meta and never-chosen tags are out.
        self.assertEqual(self.names(result), ["a", "b", "c", "d"])
        self.assertEqual([t["score"] for t in result[:3]], [0.6, 0.6, 0.6])
        self.assertEqual(result[3]["category"], "character")

    def test_implied_tag_keeps_its_own_higher_score(self):
        probs = [0.6, 0.8, 0.05, 0.0, 0.0, 0.0, 0.0]
        result = {t["name"]: t["score"] for t in self.tags.choose(probs)}
        self.assertEqual(result, {"b": 0.8, "c": 0.8, "a": 0.6})

    def test_one_threshold_and_exclusions(self):
        probs = [0.6, 0.1, 0.05, 0.3, 0.0, 0.0, 0.95]
        result = self.tags.choose(probs, threshold=0.25, exclude=["C", "never"])
        self.assertEqual(self.names(result), ["a", "b", "d"])

    def test_wrong_length(self):
        with self.assertRaises(ValueError):
            self.tags.choose([0.5])

    def test_presets(self):
        inf = float("inf")
        tags = postprocess.HydraTags(hydra_meta(), {
            "careful": [0.7, 0.9, 0.9, 0.2, 0.1, 0.1, inf],
            "strict": [0.95, 0.9, 0.9, 0.5, 0.1, 0.1, inf]})
        probs = [0.6, 0.1, 0.05, 0.3, 0.0, 0.0, 0.99]
        self.assertEqual(self.names(tags.choose(probs, "balanced")), ["a", "b", "c", "d"])
        self.assertEqual(self.names(tags.choose(probs, "careful")), ["d"])
        self.assertEqual(self.names(tags.choose(probs, "strict")), [])
        with self.assertRaises(ValueError):
            tags.choose(probs, "unknown")
        with self.assertRaises(ValueError):
            postprocess.HydraTags(hydra_meta(), {"careful": [0.5]})


class HydraPresetsFileTest(unittest.TestCase):
    """tagger/hydra_presets.json: made by a private tool from Hydra's calibration data."""

    def setUp(self):
        self.data = json.loads(postprocess.PRESETS_FILE.read_text(encoding="utf-8"))
        self.presets = postprocess.load_presets()

    def test_names_match_the_settings(self):
        from tagger.settings import FURRY_PRESETS
        self.assertEqual(tuple(self.presets), FURRY_PRESETS)

    def test_tied_to_the_pinned_tags_json(self):
        from tagger.registry import HYDRA_35
        pinned = next(f for f in HYDRA_35.files if f.name == "tags.json")
        self.assertEqual((self.data["model"], self.data["tags_sha256"]),
                         (HYDRA_35.id, pinned.sha256))

    def test_shape(self):
        table = self.data["thresholds"]
        self.assertEqual(len(table), 99)
        self.assertEqual(table, sorted(table))
        self.assertTrue(all(0 < t < 1 for t in table))
        for name, values in self.presets.items():
            self.assertEqual(len(values), self.data["tag_count"], name)

    def test_each_preset_adds_fewer_tags(self):
        inf = float("inf")
        names = list(self.presets)
        for looser, stricter in itertools.pairwise(names):
            # More tags are never added, and per tag the threshold is mostly higher.
            self.assertGreater(self.presets[stricter].count(inf), self.presets[looser].count(inf))
            higher = sum(s > t for t, s in zip(self.presets[looser], self.presets[stricter],
                                               strict=True))
            self.assertGreater(higher, len(self.presets[looser]) // 2, stricter)

    def test_balanced_is_tags_json(self):
        """With the furry tagger downloaded: balanced is exactly tags.json's thresholds."""
        from tagger import paths, store
        from tagger.registry import HYDRA_35
        path = store.model_dir(paths.models_dir(), HYDRA_35) / "tags.json"
        if not path.exists():
            self.skipTest("the furry tagger isn't downloaded")
        meta = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(postprocess.HydraTags(meta).thresholds, self.presets["balanced"])


class WdTagsTest(unittest.TestCase):
    def test_thresholds_categories_and_exclusions(self):
        rows = [{"name": "smile", "category": "0"}, {"name": "long_hair", "category": "0"},
                {"name": "hatsune_miku", "category": "4"}, {"name": "general", "category": "9"},
                {"name": "vocaloid", "category": "3"}]
        tags = postprocess.WdTags(rows)
        result = tags.choose([0.9, 0.36, 0.86, 0.99, 0.99], 0.35, 0.85, exclude=["Long Hair"])
        self.assertEqual([(t["name"], t["category"]) for t in result],
                         [("smile", "general"), ("hatsune_miku", "character")])
        self.assertEqual(tags.choose([0.9, 0.36, 0.84, 0.0, 0.0], 0.5, 0.85)[0]["name"], "smile")


# ---------------------------------------------------------------------- preprocess
def png(width, height, mode="RGBA", color=(200, 30, 30, 128)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new(mode, (width, height), color[:len(mode)]).save(buf, "PNG")
    return buf.getvalue()


@unittest.skipUnless(HAVE_IMAGING, "Auto-Tag's libraries aren't installed")
class PreprocessTest(unittest.TestCase):
    def test_wd_input(self):
        from tagger import preprocess
        x = preprocess.wd_input(png(300, 100), 448)
        self.assertEqual(x.shape, (1, 448, 448, 3))
        self.assertEqual(str(x.dtype), "float32")
        self.assertEqual(x[0, 0, 0].tolist(), [255.0, 255.0, 255.0])  # padding is white

    def test_size_for_seq(self):
        from tagger import preprocess
        self.assertEqual(preprocess.size_for_seq(100, 50), (96, 48))      # never enlarged
        h, w = preprocess.size_for_seq(3000, 2000)
        self.assertLessEqual((h // 16) * (w // 16), 1024)
        self.assertEqual((h % 16, w % 16), (0, 0))

    def test_hydra_inputs(self):
        import numpy as np

        from tagger import preprocess
        table = np.zeros((16, 16, 8), dtype=np.float32)
        inputs = preprocess.hydra_inputs(png(64, 32), table)
        self.assertEqual(inputs["patches"].shape, (1, 1024, 768))
        self.assertEqual(inputs["pos_embed"].shape, (1, 1024, 8))
        self.assertEqual(int(inputs["valid"].sum()), (64 // 16) * (32 // 16))
        self.assertLessEqual(float(inputs["patches"].max()), 1.0)

    def test_only_png_jpeg_webp_gif(self):
        import numpy as np

        from tagger import preprocess
        self.assertEqual(preprocess.image_format(png(4, 4)), "PNG")
        table = np.zeros((16, 16, 8), dtype=np.float32)
        svg = (b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
               b'<rect width="64" height="64"/></svg>')
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (32, 32)).save(buf, "TIFF")
        for data in (svg, buf.getvalue()):
            with self.assertRaises(preprocess.UnreadableImage):
                preprocess.hydra_inputs(data, table)
            with self.assertRaises(preprocess.UnreadableImage):
                preprocess.wd_input(data, 448)
        for fmt in ("JPEG", "WEBP", "GIF"):
            buf = io.BytesIO()
            Image.new("RGB", (32, 32)).save(buf, fmt)
            self.assertEqual(preprocess.image_format(buf.getvalue()), fmt)
            self.assertEqual(preprocess.hydra_inputs(buf.getvalue(), table)["patches"].shape,
                             (1, 1024, 768))

    def test_unreadable(self):
        import numpy as np

        from tagger import preprocess
        with self.assertRaises(preprocess.UnreadableImage):
            preprocess.wd_input(b"not an image", 448)
        with self.assertRaises(preprocess.UnreadableImage):
            preprocess.hydra_inputs(b"not an image", np.zeros((16, 16, 8), np.float32))


# ---------------------------------------------------------------------- limits
def run_limited(code: str, memory_cap: int, timeout: float = 60):
    env = limits.worker_env(2)
    env["PYTHONPATH"] = str(ROOT)
    proc, job = limits.spawn([sys.executable, "-c", code], env, memory_cap)
    try:
        out, _ = proc.communicate(timeout=timeout)
    finally:
        job.close()
    return proc.returncode, out.decode()


class LimitsTest(unittest.TestCase):
    def test_thread_count(self):
        self.assertEqual(limits.thread_count(24), 8)
        self.assertEqual(limits.thread_count(8), 4)
        self.assertEqual(limits.thread_count(1), 1)
        env = limits.worker_env(3, {})
        self.assertEqual(env["OMP_NUM_THREADS"], "3")
        self.assertEqual(env["MBU_TAGGER_THREADS"], "3")

    def test_pick_processors(self):
        pick = limits.pick_processors
        # A hybrid CPU: two fast cores with two logical processors each, two slow cores.
        hybrid = [(1, 0b11), (1, 0b1100), (0, 0b10000), (0, 0b100000)]
        self.assertEqual(pick(hybrid, 2), 0b0101)
        self.assertEqual(pick(hybrid, 3), 0b10101)
        # Fast cores listed after slow ones are still chosen first.
        self.assertEqual(pick([(0, 0b1), (0, 0b10), (1, 0b1100)], 1), 0b100)
        # All cores alike: one logical processor per core, in order.
        self.assertEqual(pick([(0, 0b11), (0, 0b1100), (0, 0b110000)], 2), 0b101)
        # Not enough usable cores, nothing known, or no threads: no restriction.
        self.assertEqual(pick([(0, 0b11), (0, 0)], 2), 0)
        self.assertEqual(pick([], 4), 0)
        self.assertEqual(pick(hybrid, 0), 0)

    @unittest.skipUnless(sys.platform == "win32", "processor choice is Windows only")
    def test_worker_is_kept_on_the_chosen_processors(self):
        want = limits.pick_processors(limits.cores(), 2)
        if not want:
            self.skipTest("fewer than 2 cores")
        code = ("import ctypes; k = ctypes.WinDLL('kernel32'); "
                "k.GetCurrentProcess.restype = ctypes.c_void_p; "
                "a, s = ctypes.c_size_t(), ctypes.c_size_t(); "
                "k.GetProcessAffinityMask(ctypes.c_void_p(k.GetCurrentProcess()), "
                "ctypes.byref(a), ctypes.byref(s)); print(a.value)")
        env = limits.worker_env(2)
        proc, job = limits.spawn([sys.executable, "-c", code], env, 1 << 30, threads=2)
        try:
            out, _ = proc.communicate(timeout=60)
        finally:
            job.close()
        self.assertEqual(int(out.decode().strip()), want)

    def test_priority_is_lowered(self):
        if sys.platform == "win32":
            code = ("import ctypes; k = ctypes.WinDLL('kernel32'); "
                    "k.GetCurrentProcess.restype = ctypes.c_void_p; "
                    "print(k.GetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess())))")
            code_ok = str(limits.BELOW_NORMAL_PRIORITY_CLASS)
        else:
            # getpriority reads the level itself (os.nice(0)'s answer is 0 on macOS).
            code = ("from tagger import limits; limits.limit_self(); import os; "
                    "print(os.getpriority(os.PRIO_PROCESS, 0))")
            code_ok = None
        rc, out = run_limited(code, 1 << 30)
        self.assertEqual(rc, 0)
        if code_ok is not None:
            self.assertEqual(out.strip(), code_ok)
        else:
            self.assertGreaterEqual(int(out.strip()), 10)

    @unittest.skipUnless(sys.platform == "win32", "the job object is Windows only")
    def test_memory_cap_stops_allocations(self):
        code = ("try:\n    x = bytearray(600 << 20)\n    print('allocated')\n"
                "except MemoryError:\n    print('refused')")
        _rc, out = run_limited(code, 300 << 20)
        self.assertEqual(out.strip(), "refused")

    @unittest.skipUnless(sys.platform.startswith("linux"), "RLIMIT_AS is Linux only")
    def test_address_space_cap(self):
        code = ("from tagger import limits; limits.limit_self(300 << 20)\n"
                "try:\n    x = bytearray(900 << 20)\n    print('allocated')\n"
                "except MemoryError:\n    print('refused')")
        _rc, out = run_limited(code, 300 << 20)
        self.assertEqual(out.strip(), "refused")

    def test_watchdog_ends_a_process_over_its_cap(self):
        code = ("import time; from tagger import limits; limits.start_watchdog(150 << 20, 0.05)\n"
                "x = bytearray(400 << 20)\nfor i in range(0, len(x), 4096): x[i] = 1\n"
                "time.sleep(5); print('still running')")
        rc, out = run_limited(code, 2 << 30)
        self.assertEqual(rc, limits.EXIT_OVER_MEMORY)
        self.assertNotIn("still running", out)

    @unittest.skipUnless(sys.platform == "win32", "the job object is Windows only")
    def test_closing_the_job_ends_the_worker(self):
        proc, job = limits.spawn([sys.executable, "-c", "import time; time.sleep(60)"],
                                 limits.worker_env(1), 1 << 30)
        try:
            job.close()
            self.assertIsNotNone(proc.wait(10))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(10)
            proc.stdin.close()
            proc.stdout.close()


# ---------------------------------------------------------------------- worker protocol
class ProtocolTest(unittest.TestCase):
    def test_round_trip_and_limits(self):
        buf = io.BytesIO()
        worker.write_msg(buf, {"op": "tag", "size": 3}, b"abc")
        buf.seek(0)
        self.assertEqual(worker.read_msg(buf), {"op": "tag", "size": 3})
        self.assertEqual(worker.read_payload(buf, 3), b"abc")
        with self.assertRaises(EOFError):
            worker.read_msg(io.BytesIO(b"\x00\x00"))
        with self.assertRaises(ValueError):
            worker.read_msg(io.BytesIO(b"\xff\xff\xff\xff"))
        with self.assertRaises(ValueError):
            worker.read_payload(io.BytesIO(), -1)

    def test_error_kinds_never_carry_the_message(self):
        self.assertEqual(worker.error_kind(MemoryError()), "memory")
        self.assertEqual(worker.error_kind(RuntimeError(
            r"Failed to allocate memory for C:\Users\someone\x")), "memory")
        self.assertEqual(worker.error_kind(RuntimeError(r"C:\Users\someone\model.onnx")),
                         "failed")
        # Without Auto-Tag's libraries (numpy can't load), the kind is still given.
        with mock.patch.dict(sys.modules, {"tagger.preprocess": None}):
            self.assertEqual(worker.error_kind(ImportError("no numpy")), "failed")
            self.assertEqual(worker.error_kind(MemoryError()), "memory")
        if HAVE_IMAGING:
            from tagger.preprocess import UnreadableImage
            self.assertEqual(worker.error_kind(UnreadableImage("x")), "image")


# ---------------------------------------------------------------------- engine
def fake_model(kind: str, mode: str) -> tuple[Model, bytes]:
    data = mode.encode()
    return Model(id=f"fake-{kind}", kind=kind, name=f"Fake {kind}", repo="x/y",
                 revision="0" * 40,
                 files=(ModelFile("mode.txt", len(data), hashlib.sha256(data).hexdigest()),),
                 license="MIT", credit="test"), data


class EngineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.engines = []

    def tearDown(self):
        for e in self.engines:
            e.stop()
            if e._idle is not None:
                e._idle.cancel()
        self._tmp.cleanup()

    def make(self, modes: dict, install=True, settings=None, **kw):
        models = {}
        for kind, mode in modes.items():
            model, data = fake_model(kind, mode)
            models[kind] = model
            if install:
                d = store.model_dir(self.root, model)
                d.mkdir(parents=True, exist_ok=True)
                (d / "mode.txt").write_bytes(data)
        kw.setdefault("worker_script", FAKE_WORKER)
        kw.setdefault("reason", lambda kind: "")
        kw.setdefault("threads", 2)
        e = engine.Engine(settings or Settings(), self.root, models=models, **kw)
        self.engines.append(e)
        return e

    @staticmethod
    def pid(result):
        return result["tags"][0]["name"]

    def test_tags_and_reuses_the_worker(self):
        e = self.make({"furry": "ok"})
        first = e.tag("furry", b"12345")
        self.assertEqual(first["model"], "Fake furry")
        names = [t["name"] for t in first["tags"]]
        self.assertIn("bytes_5", names)
        self.assertIn("threads_2", names)
        self.assertIn("env_2", names)          # the thread-count variables reach the worker
        self.assertEqual(self.pid(e.tag("furry", b"x")), self.pid(first))
        self.assertEqual(e.loaded_kind(), "furry")

    def test_switching_kinds_replaces_the_worker(self):
        e = self.make({"furry": "ok", "anime": "ok"})
        a = self.pid(e.tag("furry", b"x"))
        old = e._worker.proc
        b = self.pid(e.tag("anime", b"x"))
        self.assertNotEqual(a, b)
        self.assertIsNotNone(old.poll())       # the first worker has ended
        self.assertEqual(e.loaded_kind(), "anime")

    def test_crash_is_reported_and_the_next_run_starts_fresh(self):
        e = self.make({"furry": "crash"})
        with self.assertLogs("mbu.tagger", "ERROR"), self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_FAILED)
        self.assertIsNone(e.loaded_kind())
        d = store.model_dir(self.root, e.models["furry"])
        (d / "mode.txt").write_bytes(b"ok")
        e.models["furry"] = fake_model("furry", "ok")[0]
        self.assertTrue(e.tag("furry", b"x")["tags"])

    def test_over_memory_exit(self):
        e = self.make({"furry": "memory_exit"})
        with self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_MEMORY)

    def test_timeout_stops_the_worker(self):
        e = self.make({"furry": "hang"}, run_timeout=1.5)
        started = time.monotonic()
        with self.assertLogs("mbu.tagger", "ERROR"), self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_TIMEOUT)
        self.assertLess(time.monotonic() - started, 15)
        self.assertIsNone(e.loaded_kind())

    def test_load_timeout(self):
        e = self.make({"furry": "slow_load"}, load_timeout=1.5)
        with self.assertLogs("mbu.tagger", "ERROR"), self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_TIMEOUT)

    def test_unreadable_image_keeps_the_worker(self):
        e = self.make({"furry": "image"})
        with self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual((str(cm.exception), cm.exception.status), (engine.MSG_IMAGE, 400))
        self.assertEqual(e.loaded_kind(), "furry")

    def test_load_memory(self):
        e = self.make({"furry": "load_memory"})
        with self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_MEMORY)

    def test_load_error_with_good_files(self):
        e = self.make({"furry": "load_error"})
        with self.assertLogs("mbu.tagger", "ERROR"), self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_FAILED)
        self.assertTrue(e.installed("furry"))  # nothing deleted: the files were fine

    def test_stop_between_runs_waits_for_a_run(self):
        e = self.make({"furry": "slow_run"})
        box = {}
        t = threading.Thread(target=lambda: box.update(r=e.tag("furry", b"x")))
        t.start()
        deadline = time.monotonic() + 10
        while not e.busy() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(e.busy())
        e.stop_between_runs()        # waits for the run, then ends the worker
        t.join(10)
        self.assertTrue(box["r"]["tags"], "the run finished instead of being cut off")
        self.assertIsNone(e.loaded_kind())

    def test_runs_on_the_environment_python(self):
        class Rt:
            state_now = "ready"

            def state(self):
                return self.state_now

            def python(self):
                return sys.executable  # stands in for the environment's Python

            def status(self):
                return {"state": self.state_now}

        rt = Rt()
        e = self.make({"furry": "ok"}, runtime=rt)
        self.assertEqual(e.python, sys.executable)
        self.assertEqual(self.pid(e.tag("furry", b"x")), self.pid(e.tag("furry", b"y")))
        self.assertEqual(e.status()["libraries"], {"state": "ready"})
        e.stop()
        for state, message in (("installing", engine.MSG_INSTALLING),
                               ("missing", engine.MSG_LIBRARIES),
                               ("outdated", engine.MSG_LIBRARIES)):
            rt.state_now = state
            with self.assertRaises(engine.TagError) as cm:
                e.tag("furry", b"x")
            self.assertEqual((str(cm.exception), cm.exception.status), (message, 409))
        # A Python given outright (tests, a developer's setup) needs no environment.
        e2 = self.make({"furry": "ok"}, runtime=rt, python=sys.executable)
        self.assertTrue(e2.tag("furry", b"x")["tags"])
        self.assertEqual(e2.status()["libraries"]["state"], "ready")

    def test_not_installed_unavailable_and_unknown(self):
        e = self.make({"furry": "ok"}, install=False)
        with self.assertRaises(engine.TagError) as cm:
            e.tag("furry", b"x")
        self.assertEqual((str(cm.exception), cm.exception.status),
                         (engine.MSG_NOT_INSTALLED, 409))
        e2 = self.make({"furry": "ok"}, reason=lambda kind: engine.MSG_LIBRARIES)
        with self.assertRaises(engine.TagError) as cm:
            e2.tag("furry", b"x")
        self.assertEqual(str(cm.exception), engine.MSG_LIBRARIES)
        with self.assertRaises(engine.TagError) as cm:
            e2.tag("dragon", b"x")
        self.assertEqual(cm.exception.status, 400)

    def test_one_run_at_a_time(self):
        e = self.make({"furry": "ok"})
        e.tag("furry", b"x")  # load first
        real_run, inside, overlap = e._run, [], []

        def slow_run(model, data):
            inside.append(1)
            if len(inside) > 1:
                overlap.append(1)
            time.sleep(0.3)
            result = real_run(model, data)
            inside.pop()
            return result

        e._run = slow_run
        threads = [threading.Thread(target=e.tag, args=("furry", b"x")) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(overlap, [])

    def test_unloads_when_idle(self):
        e = self.make({"furry": "ok"}, settings=replace(Settings(), unload_after_minutes=1))
        e.tag("furry", b"x")
        proc = e._worker.proc
        e._last_run -= 120  # as if two minutes had passed
        with self.assertLogs("mbu.tagger", "INFO"):
            e._unload_if_idle()
        self.assertIsNone(e._worker)
        self.assertIsNotNone(proc.wait(10))

    def test_status(self):
        e = self.make({"furry": "ok"}, settings=replace(Settings(), max_new_tags=42))
        s = e.status()
        self.assertEqual(s["max_new_tags"], 42)
        self.assertFalse(s["busy"])
        furry = s["kinds"]["furry"]
        self.assertEqual((furry["available"], furry["reason"], furry["installed"]),
                         (True, "", True))
        self.assertEqual(furry["model"]["name"], "Fake furry")
        self.assertEqual(furry["download"]["state"], "idle")
        self.assertNotIn(str(self.root), json.dumps(s))
        self.assertEqual(furry["space"], "")

    def test_installed_is_remembered_until_a_file_changes(self):
        e = self.make({"furry": "ok"})
        with mock.patch.object(store, "installed", wraps=store.installed) as real:
            self.assertTrue(e.installed("furry"))
            self.assertTrue(e.installed("furry"))
            self.assertEqual(real.call_count, 1)
            d = store.model_dir(self.root, e.models["furry"])
            (d / "mode.txt").write_bytes(b"xx")  # different contents, same size
            os.utime(d / "mode.txt", ns=(1, 1))
            self.assertFalse(e.installed("furry"))
            self.assertEqual(real.call_count, 2)

    def test_status_reports_missing_space_before_the_download(self):
        e = self.make({"furry": "ok"}, install=False)
        with mock.patch.object(store, "check_space",
                               side_effect=store.DownloadError("Not enough space.")):
            furry = e.status()["kinds"]["furry"]
        self.assertEqual((furry["installed"], furry["space"]), (False, "Not enough space."))


class UnavailableReasonTest(unittest.TestCase):
    def test_order_of_reasons(self):
        with mock.patch.object(engine, "system_reason", return_value=""), \
                mock.patch.object(engine.backend, "missing_libraries", return_value=[]), \
                mock.patch.object(engine.backend, "windows_runtime_missing", return_value=True):
            self.assertEqual(engine.unavailable_reason("furry"), engine.MSG_RUNTIME)
        with mock.patch.object(engine, "system_reason", return_value=""), \
                mock.patch.object(engine.backend, "missing_libraries", return_value=["numpy"]):
            self.assertEqual(engine.unavailable_reason("furry"), engine.MSG_LIBRARIES)
        with mock.patch.object(engine, "system_reason", return_value=engine.MSG_SYSTEM):
            self.assertEqual(engine.unavailable_reason("anime"), engine.MSG_SYSTEM)

    def test_with_the_environment(self):
        from tagger import runtime

        class Rt:
            def __init__(self, state, found):
                self._state, self.found = state, found

            def state(self):
                return self._state

            def python_found(self):
                return self.found

            def site_packages(self):
                return Path("site")

        with mock.patch.object(engine, "system_reason", return_value=""), \
                mock.patch.object(engine.backend, "windows_runtime_missing", return_value=False):
            # No Python to build it with: only matters while it isn't built.
            self.assertEqual(engine.unavailable_reason("furry", Rt("missing", False)),
                             runtime.MSG_NO_PYTHON)
            self.assertEqual(engine.unavailable_reason("furry", Rt("outdated", False)),
                             runtime.MSG_NO_PYTHON)
            self.assertEqual(engine.unavailable_reason("furry", Rt("ready", False)), "")
            # Not installed yet is not a reason: the page offers to install.
            self.assertEqual(engine.unavailable_reason("furry", Rt("missing", True)), "")
        with mock.patch.object(engine, "system_reason", return_value=""), \
                mock.patch.object(engine.backend, "windows_runtime_missing",
                                  return_value=True) as vc:
            self.assertEqual(engine.unavailable_reason("anime", Rt("ready", True)),
                             engine.MSG_RUNTIME)
            vc.assert_called_with(Path("site"))
            # Checked before installing, too: the DLLs don't come with ONNX Runtime.
            self.assertEqual(engine.unavailable_reason("anime", Rt("missing", True)),
                             engine.MSG_RUNTIME)

    @unittest.skipUnless(sys.platform == "win32" and HAVE_ORT, "Windows with ONNX Runtime")
    def test_runtime_found_here(self):
        from tagger import backend
        self.assertFalse(backend.windows_runtime_missing())


class SystemReasonTest(unittest.TestCase):
    def test_reasons(self):
        # The computer's kind only: the Python version and bitness are the environment's.
        r = engine.system_reason
        glibc = ("glibc", "2.35")
        self.assertEqual(r("win32", "AMD64"), "")
        self.assertEqual(r("win32", "ARM64"), "")
        self.assertEqual(r("win32", "x86"), engine.MSG_SYSTEM)
        self.assertEqual(r("darwin", "x86_64", mac_version="15.1"), engine.MSG_SYSTEM)
        self.assertEqual(r("darwin", "arm64", mac_version="14.0"), "")
        self.assertEqual(r("darwin", "arm64", mac_version="15.6.1"), "")
        # ONNX Runtime's Mac wheels need macOS 14; the Linux ones glibc 2.28.
        self.assertEqual(r("darwin", "arm64", mac_version="13.6"), engine.MSG_SYSTEM)
        self.assertEqual(r("darwin", "arm64", mac_version=""), engine.MSG_SYSTEM)
        self.assertEqual(r("linux", "aarch64", libc=glibc), "")
        self.assertEqual(r("linux", "x86_64", libc=("glibc", "2.28")), "")
        self.assertEqual(r("linux", "x86_64", libc=("glibc", "2.27")), engine.MSG_SYSTEM)
        self.assertEqual(r("linux", "x86_64", libc=("", "")), engine.MSG_SYSTEM)  # musl
        self.assertEqual(r("linux", "armv7l", libc=glibc), engine.MSG_SYSTEM)
        self.assertEqual(r("freebsd14", "amd64"), engine.MSG_SYSTEM)

    def test_this_computer(self):
        if sys.platform == "win32" and sys.maxsize > 2**32:
            self.assertEqual(engine.system_reason(), "")


@unittest.skipUnless(HAVE_ORT and HAVE_IMAGING, "Auto-Tag's libraries aren't installed")
class RealWorkerTest(unittest.TestCase):
    """The real worker.py, under the real limits, with a damaged model file."""

    def test_damaged_model_is_reported_and_removed(self):
        junk = b"this is not an onnx model"
        tags = json.dumps({"tags": []}).encode()
        pos = b"x"
        model = Model(
            id="broken", kind="furry", name="Broken", repo="x/y", revision="0" * 40,
            files=(ModelFile("model.onnx", len(junk), hashlib.sha256(b"other").hexdigest()),
                   ModelFile("tags.json", len(tags), hashlib.sha256(tags).hexdigest()),
                   ModelFile("pos_embed.npy", 1, hashlib.sha256(pos).hexdigest())),
            license="MIT", credit="test")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = store.model_dir(root, model)
            d.mkdir(parents=True)
            (d / "model.onnx").write_bytes(junk)
            (d / "tags.json").write_bytes(tags)
            (d / "pos_embed.npy").write_bytes(pos)
            e = engine.Engine(Settings(), root, models={"furry": model}, threads=1,
                              reason=lambda kind: "")
            # Present with the right sizes; only the small-file hash check would notice, so
            # skip it here to reach the worker's load.
            with mock.patch.object(engine.Engine, "installed", return_value=True), \
                    self.assertLogs("mbu.tagger", "ERROR") as logs, \
                    self.assertRaises(engine.TagError) as cm:
                e.tag("furry", b"x")
            e.stop()
            self.assertEqual(str(cm.exception), engine.MSG_DAMAGED)
            self.assertFalse((d / "model.onnx").exists())
            self.assertTrue((d / "tags.json").exists())
            self.assertNotIn(tmp, "\n".join(logs.output))


# ---------------------------------------------------------------------- routes
class FakeRuntime:
    def __init__(self):
        self.state_now, self.found, self.space = "missing", True, ""
        self.started, self.cancelled = [], 0

    def state(self):
        return self.state_now

    def python_found(self):
        return self.found

    def check_space(self):
        return self.space

    def start(self, before=None):
        self.started.append(before)
        self.state_now = "installing"
        return True

    def cancel(self):
        self.cancelled += 1

    def status(self):
        return {"state": self.state_now}


class FakeEngine:
    def __init__(self):
        self.runtime = FakeRuntime()
        self.is_busy = False
        self.models = {"furry": None, "anime": None}
        self.root = Path("unused")
        self.reasons = {"furry": "", "anime": ""}
        self.is_installed = {"furry": True, "anime": False}
        self.result = {"tags": [{"name": "fox", "category": "species", "score": 0.9}],
                       "seconds": 1.0, "model": "Hydra 3.5"}
        self.error = None

    def reason(self, kind):
        return self.reasons[kind]

    def busy(self):
        return self.is_busy

    def stop(self):
        pass

    def stop_between_runs(self):
        pass

    def installed(self, kind):
        return self.is_installed[kind]

    def model(self, kind):
        return kind

    def status(self, downloader):
        return {"kinds": {k: {"available": True} for k in self.models}, "busy": False,
                "max_new_tags": 200}

    def tag(self, kind, data):
        if self.error:
            raise self.error
        return dict(self.result, seen=len(data))


class FakeDownloader:
    def __init__(self):
        self.started, self.cancelled = [], []
        self.running = None

    def busy(self):
        return self.running is not None

    def running_kind(self):
        return self.running

    def start(self, model, root):
        self.started.append(model)
        return True

    def cancel(self, kind=None):
        self.cancelled.append(kind)

    def status(self, kind):
        return {"state": "running", "done": 0, "total": 10, "message": ""}


class RoutesTest(unittest.TestCase):
    BASE = "http://127.0.0.1:5000"

    def setUp(self):
        import app as app_module
        self.app = app_module
        self.client = app_module.app.test_client()
        self.engine, self.downloader = FakeEngine(), FakeDownloader()
        self._saved = dict(app_module._autotag)
        app_module._autotag.clear()
        app_module._autotag.update(engine=self.engine, downloader=self.downloader)

    def tearDown(self):
        self.app._autotag.clear()
        self.app._autotag.update(self._saved)

    def post(self, path, data, token=True):
        headers = {"X-CSRF-Token": self.app.CSRF_TOKEN} if token else {}
        return self.client.post(path, data=data, base_url=self.BASE, headers=headers)

    def test_status(self):
        resp = self.client.get("/autotag/status", base_url=self.BASE)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["max_new_tags"], 200)

    def test_guard_on_every_route(self):
        self.assertEqual(self.client.get("/autotag/status", base_url="http://evil:5000")
                         .status_code, 403)
        for path in ("/autotag/download", "/autotag/cancel", "/autotag/tag",
                     "/autotag/install", "/autotag/install/cancel"):
            self.assertEqual(self.post(path, {"kind": "furry"}, token=False).status_code, 403)

    def test_install(self):
        rt = self.engine.runtime
        resp = self.post("/autotag/install", {})
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.get_json()["libraries"], {"state": "installing"})
        self.assertEqual(rt.started, [self.engine.stop_between_runs])  # stopped first
        # Already running: followed, not restarted.
        self.assertEqual(self.post("/autotag/install", {}).status_code, 202)
        self.assertEqual(len(rt.started), 1)
        self.assertEqual(self.post("/autotag/install/cancel", {}).status_code, 200)
        self.assertEqual(rt.cancelled, 1)

    def test_install_refused(self):
        from tagger import runtime
        rt = self.engine.runtime
        rt.state_now = "ready"
        self.assertEqual(self.post("/autotag/install", {}).status_code, 409)
        rt.state_now = "outdated"
        self.engine.is_busy = True
        self.assertEqual(self.post("/autotag/install", {}).status_code, 409)
        self.engine.is_busy = False
        rt.found = False
        resp = self.post("/autotag/install", {})
        self.assertEqual((resp.status_code, resp.get_json()["errors"]),
                         (409, [runtime.MSG_NO_PYTHON]))
        rt.found, rt.space = True, runtime.MSG_NO_SPACE
        self.assertEqual(self.post("/autotag/install", {}).status_code, 507)
        rt.space = ""
        # Whatever greys the button (the computer, the Visual C++ runtime) refuses it too.
        from tagger import engine as engine_mod
        self.engine.reasons["anime"] = engine_mod.MSG_RUNTIME
        resp = self.post("/autotag/install", {})
        self.assertEqual((resp.status_code, resp.get_json()["errors"]), (409, [engine_mod.MSG_RUNTIME]))
        self.engine.reasons["anime"] = ""
        self.assertEqual(rt.started, [])
        self.engine.runtime = None  # a developer's own setup: nothing to install
        self.assertEqual(self.post("/autotag/install", {}).status_code, 409)
        self.assertEqual(self.post("/autotag/install/cancel", {}).status_code, 200)

    def test_tag(self):
        with self.assertLogs("mbu", "INFO"):
            resp = self.post("/autotag/tag", {"kind": "furry",
                                              "file": (io.BytesIO(b"image"), "a.png")})
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(body["tags"][0]["name"], "fox")
        self.assertEqual(body["seen"], 5)

    def test_tag_errors(self):
        self.assertEqual(self.post("/autotag/tag", {"kind": "dragon"}).status_code, 400)
        resp = self.post("/autotag/tag", {"kind": "furry"})
        self.assertEqual(resp.get_json(), {"errors": [engine.MSG_IMAGE]})
        self.engine.error = engine.TagError(engine.MSG_MEMORY)
        resp = self.post("/autotag/tag", {"kind": "furry", "file": (io.BytesIO(b"x"), "a.png")})
        self.assertEqual((resp.status_code, resp.get_json()),
                         (500, {"errors": [engine.MSG_MEMORY]}))
        self.engine.error = RuntimeError(r"C:\Users\someone\models")
        with self.assertLogs("mbu", "ERROR"):
            resp = self.post("/autotag/tag", {"kind": "furry",
                                              "file": (io.BytesIO(b"x"), "a.png")})
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("someone", resp.get_data(as_text=True))

    def test_download(self):
        with mock.patch.object(store, "check_space"):
            resp = self.post("/autotag/download", {"kind": "anime"})
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(self.downloader.started, ["anime"])
        self.assertEqual(self.post("/autotag/download", {"kind": "furry"}).status_code, 409)
        self.engine.reasons["anime"] = engine.MSG_SYSTEM
        resp = self.post("/autotag/download", {"kind": "anime"})
        self.assertEqual((resp.status_code, resp.get_json()),
                         (409, {"errors": [engine.MSG_SYSTEM]}))

    def test_one_download_at_a_time(self):
        self.downloader.running = "furry"
        resp = self.post("/autotag/download", {"kind": "anime"})
        self.assertEqual(resp.status_code, 409)
        self.assertIn("other tagger is downloading", resp.get_json()["errors"][0])
        self.downloader.running = "anime"
        self.assertEqual(self.post("/autotag/download", {"kind": "anime"}).status_code, 202)
        self.assertEqual(self.downloader.started, [])  # already running: followed, not restarted

    def test_download_without_space(self):
        with mock.patch.object(store, "check_space",
                               side_effect=store.DownloadError("Not enough space.")):
            resp = self.post("/autotag/download", {"kind": "anime"})
        self.assertEqual((resp.status_code, resp.get_json()),
                         (507, {"errors": ["Not enough space."]}))
        self.assertEqual(self.downloader.started, [])

    def test_cancel(self):
        self.assertEqual(self.post("/autotag/cancel", {"kind": "anime"}).status_code, 200)
        self.assertEqual(self.downloader.cancelled, ["anime"])
        self.assertEqual(self.post("/autotag/cancel", {"kind": "x"}).status_code, 400)


class TaggerRequirementsTest(unittest.TestCase):
    """requirements-tagger.txt pins every library exactly, with hashes, so pip installs only
    those prebuilt files; pyvips's Python code ships with the app instead."""

    def requirements(self):
        text = (ROOT / "requirements-tagger.txt").read_text(encoding="utf-8")
        blocks, current = [], ""
        for line in text.splitlines():
            if line.rstrip().endswith("\\"):
                current += line.rstrip()[:-1] + " "
                continue
            line = current + line
            current = ""
            if line.strip() and not line.lstrip().startswith("#"):
                blocks.append(line)
        return blocks

    def test_every_requirement_is_exact_and_hashed(self):
        reqs = self.requirements()
        self.assertGreaterEqual(len(reqs), 10)
        for req in reqs:
            name = req.split("==")[0].strip()
            with self.subTest(name):
                self.assertRegex(req, r"^[A-Za-z0-9_.-]+==[0-9][^ ;]* ;")
                self.assertRegex(req, r"--hash=sha256:[0-9a-f]{64}")
                self.assertNotEqual(name.lower(), "pyvips")

    def test_pyvips_copy_is_complete(self):
        vendor = ROOT / "tagger" / "vendor" / "pyvips"
        for name in ("__init__.py", "vimage.py", "LICENSE.txt", "VENDORED.txt"):
            self.assertTrue((vendor / name).is_file(), name)

    @unittest.skipUnless(HAVE_IMAGING, "needs numpy, Pillow and pyvips-binary")
    def test_the_copy_is_the_one_used(self):
        code = ("import sys; sys.path.insert(0, '.'); from tagger import preprocess; "
                "v = preprocess._pyvips(); print(v.__file__, v.API_mode)")
        out = subprocess.run([sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True,
                             text=True, timeout=60, check=False)
        path, api = out.stdout.split()
        self.assertEqual(Path(path).resolve().parent,
                         (ROOT / "tagger" / "vendor" / "pyvips").resolve(), out.stderr[-500:])
        self.assertEqual(api, "True")  # the fast mode, through pyvips-binary


class AppStartTest(unittest.TestCase):
    def test_importing_the_app_loads_no_model_library(self):
        code = ("import sys, app; heavy = {'onnxruntime', 'numpy', 'PIL', 'pyvips'}; "
                "print(sorted(heavy & set(sys.modules)))")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                             text=True, timeout=60, env=dict(os.environ), check=False)
        self.assertEqual(out.stdout.strip(), "[]", out.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
