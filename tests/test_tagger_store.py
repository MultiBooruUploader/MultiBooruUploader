"""Auto-Tag: downloading and checking models, against a fake Hugging Face (no network)."""

import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tagger import store
from tagger.registry import Model, ModelFile


def setUpModule():
    # The downloader logs each finished download at INFO; keep the test output clean.
    # (assertLogs still sees the lines where a test checks them.)
    import logging
    logging.getLogger("mbu.tagger").setLevel(logging.WARNING)


def tearDownModule():
    import logging
    logging.getLogger("mbu.tagger").setLevel(logging.NOTSET)


UA = "MultiBooruUploader/test"


def make_model(contents: dict[str, bytes]) -> Model:
    return Model(id="test-model", kind="furry", name="Test", repo="someone/test",
                 revision="0" * 40,
                 files=tuple(ModelFile(n, len(b), hashlib.sha256(b).hexdigest())
                             for n, b in contents.items()),
                 license="Apache-2.0", credit="tests")


class FakeResponse:
    def __init__(self, status, body=b"", headers=None, chunk_cb=None):
        self.status_code = status
        self.body = body
        self.headers = headers or {}
        self.chunk_cb = chunk_cb
        self.closed = False

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            if self.chunk_cb:
                self.chunk_cb(i)
            yield self.body[i:i + size]

    def close(self):
        self.closed = True


class FakeHub:
    """Serves files by URL, honours Range, and can be told to misbehave."""

    def __init__(self, files: dict[str, bytes], model: Model):
        self.by_url = {model.url(f): files[f.name] for f in model.files}
        self.requests = []
        self.redirect_to = None      # url -> where to send it
        self.ignore_range = False
        self.cut_after = None        # serve only this many bytes, then stop
        self.corrupt = False
        self.status = None
        self.raise_exc = None
        self.chunk_cb = None

    def session(self):
        hub = self

        class Session:
            trust_env = True

            def get(self, url, headers=None, stream=False, timeout=None, allow_redirects=True):
                hub.requests.append((url, dict(headers or {}), allow_redirects, timeout))
                assert allow_redirects is False
                if hub.raise_exc:
                    raise hub.raise_exc
                if hub.redirect_to and url in hub.redirect_to:
                    return FakeResponse(302, headers={"Location": hub.redirect_to[url]})
                if hub.status:
                    return FakeResponse(hub.status)
                body = hub.by_url.get(url.split("?")[0])
                if body is None:
                    # The CDN host serves the same bytes as the original URL.
                    body = next(iter(hub.by_url.values())) if "cdn" in url else None
                if body is None:
                    return FakeResponse(404)
                if hub.corrupt:
                    body = b"x" + body[1:]
                start, status, extra = 0, 200, {}
                rng = (headers or {}).get("Range")
                if rng and not hub.ignore_range:
                    start = int(rng.split("=")[1].rstrip("-"))
                    status = 206
                    extra = {"Content-Range": f"bytes {start}-{len(body) - 1}/{len(body)}"}
                data = body[start:]
                if hub.cut_after is not None:
                    data = data[:hub.cut_after]
                return FakeResponse(status, data, extra, hub.chunk_cb)

        return Session()


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "models"
        self.files = {"model.onnx": bytes(range(256)) * 9000,      # about 2.3 MB
                      "tags.json": b'{"tags": []}'}
        self.model = make_model(self.files)
        self.hub = FakeHub(self.files, self.model)
        self.dl = store.Downloader(UA, session_factory=self.hub.session)
        p = mock.patch.object(store, "CHUNK", 64 << 10)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(store, "RESUME_ROLLBACK", 100_000)
        q.start()
        self.addCleanup(q.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return store.model_dir(self.root, self.model) / name

    def test_download_installs_and_checks(self):
        self.assertFalse(store.installed(self.root, self.model))
        st = self.dl.run(self.model, self.root)
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["done"], self.model.size)
        self.assertTrue(store.installed(self.root, self.model))
        for name, body in self.files.items():
            self.assertEqual(self.path(name).read_bytes(), body)
            self.assertFalse(self.path(name + ".part").exists())
        # Pinned URLs, a plain User-Agent, no login.
        for url, headers, _, timeout in self.hub.requests:
            self.assertIn("/resolve/" + "0" * 40 + "/", url)
            self.assertEqual(headers["User-Agent"], UA)
            self.assertNotIn("Authorization", headers)
            self.assertNotIn("Cookie", headers)
            self.assertEqual(timeout, store.TIMEOUT)

    def test_installed_files_are_not_downloaded_again(self):
        self.dl.run(self.model, self.root)
        self.hub.requests.clear()
        self.assertEqual(self.dl.run(self.model, self.root)["state"], "done")
        self.assertEqual(self.hub.requests, [])

    def test_small_file_of_zeros_is_not_installed(self):
        # What a crash left behind in the trial: right size, all zeros.
        self.dl.run(self.model, self.root)
        self.path("tags.json").write_bytes(bytes(len(self.files["tags.json"])))
        self.assertFalse(store.installed(self.root, self.model))
        self.assertEqual(self.dl.run(self.model, self.root)["state"], "done")
        self.assertEqual(self.path("tags.json").read_bytes(), self.files["tags.json"])

    def test_damaged_large_file_found_by_full_check(self):
        self.dl.run(self.model, self.root)
        data = bytearray(self.files["model.onnx"])
        data[1000] ^= 0xFF
        self.path("model.onnx").write_bytes(bytes(data))
        with mock.patch.object(store, "SMALL_FILE", 10):
            self.assertTrue(store.installed(self.root, self.model))   # size only
            self.assertEqual(store.damaged_files(self.root, self.model), ["model.onnx"])
            self.assertFalse(store.installed(self.root, self.model))

    def test_resume_after_cut(self):
        self.hub.cut_after = 1_000_000
        st = self.dl.run(self.model, self.root)
        self.assertEqual(st["state"], "failed")
        self.assertEqual(st["message"], store.MSG_NO_CONNECTION)
        part = self.path("model.onnx.part")
        self.assertEqual(part.stat().st_size, 1_000_000)
        self.hub.cut_after = None
        self.hub.requests.clear()
        st = self.dl.run(self.model, self.root)
        self.assertEqual(st["state"], "done", st)
        # Resumed, minus the rollback.
        self.assertEqual(self.hub.requests[0][1]["Range"], f"bytes={1_000_000 - 100_000}-")
        self.assertEqual(self.path("model.onnx").read_bytes(), self.files["model.onnx"])

    def test_damaged_end_of_part_is_fetched_again(self):
        self.hub.cut_after = 1_000_000
        self.dl.run(self.model, self.root)
        part = self.path("model.onnx.part")
        data = bytearray(part.read_bytes())
        data[-50:] = bytes(50)          # the crash damage the rollback is for
        part.write_bytes(bytes(data))
        self.hub.cut_after = None
        self.assertEqual(self.dl.run(self.model, self.root)["state"], "done")
        self.assertEqual(self.path("model.onnx").read_bytes(), self.files["model.onnx"])

    def test_server_ignoring_range_starts_again(self):
        self.hub.cut_after = 500_000
        self.dl.run(self.model, self.root)
        self.hub.cut_after = None
        self.hub.ignore_range = True
        self.assertEqual(self.dl.run(self.model, self.root)["state"], "done")
        self.assertEqual(self.path("model.onnx").read_bytes(), self.files["model.onnx"])

    def test_hash_mismatch_deletes_part(self):
        self.hub.corrupt = True
        st = self.dl.run(self.model, self.root)
        self.assertEqual((st["state"], st["message"]), ("failed", store.MSG_DAMAGED))
        self.assertFalse(self.path("model.onnx.part").exists())
        self.assertFalse(self.path("model.onnx").exists())

    def test_oversized_download_is_refused(self):
        big = self.files["model.onnx"] + b"extra"
        self.hub.by_url[self.model.url(self.model.files[0])] = big
        st = self.dl.run(self.model, self.root)
        self.assertEqual(st["message"], store.MSG_DAMAGED)
        self.assertFalse(self.path("model.onnx").exists())

    def test_redirects(self):
        f = self.model.files[0]
        url = self.model.url(f)
        self.hub.redirect_to = {url: "https://cdn-lfs.huggingface.co/blob/abc"}
        self.assertEqual(self.dl.run(self.model, self.root)["state"], "done")
        self.assertEqual(self.hub.requests[1][0], "https://cdn-lfs.huggingface.co/blob/abc")

    def test_redirect_to_other_host_is_refused(self):
        for target in ("https://evil.example/x", "http://cdn-lfs.huggingface.co/x",
                       "https://huggingface.co.evil.example/x"):
            self.hub.requests.clear()
            self.hub.redirect_to = {self.model.url(self.model.files[0]): target}
            st = self.dl.run(self.model, self.root)
            self.assertEqual((st["state"], st["message"]), ("failed", store.MSG_FAILED), target)
            self.assertNotIn(target, [r[0] for r in self.hub.requests])

    def test_host_ok(self):
        self.assertTrue(store.host_ok("https://huggingface.co/a"))
        self.assertTrue(store.host_ok("https://cas-bridge.xethub.hf.co/a"))
        self.assertTrue(store.host_ok("https://cdn-lfs-us-1.huggingface.co/a"))
        self.assertFalse(store.host_ok("http://huggingface.co/a"))
        self.assertFalse(store.host_ok("https://nothuggingface.co/a"))
        self.assertFalse(store.host_ok("https://huggingface.co.example/a"))

    def test_http_error_and_no_connection(self):
        self.hub.status = 404
        self.assertEqual(self.dl.run(self.model, self.root)["message"], store.MSG_FAILED)
        self.hub.status = None
        import requests
        self.hub.raise_exc = requests.ConnectionError("no route")
        self.assertEqual(self.dl.run(self.model, self.root)["message"], store.MSG_NO_CONNECTION)
        self.hub.raise_exc = requests.Timeout("slow")
        self.assertEqual(self.dl.run(self.model, self.root)["message"], store.MSG_NO_CONNECTION)

    def test_not_enough_space(self):
        with mock.patch.object(store, "free_space", return_value=1000):
            st = self.dl.run(self.model, self.root)
        self.assertEqual(st["state"], "failed")
        self.assertIn("There isn't enough free space", st["message"])
        self.assertIn("the models folder", st["message"])
        self.assertNotIn(self.tmp.name, st["message"])
        self.assertEqual(self.hub.requests, [])

    def test_cancel_keeps_the_part(self):
        started = threading.Event()

        def on_chunk(i):
            if i >= 5 * (64 << 10):
                started.set()
                self.dl.cancel()

        self.hub.chunk_cb = on_chunk
        self.assertTrue(self.dl.start(self.model, self.root))
        self.dl._thread.join(10)
        st = self.dl.status("furry")
        self.assertEqual((st["state"], st["message"]), ("failed", store.MSG_CANCELLED))
        self.assertTrue(self.path("model.onnx.part").exists())
        self.hub.chunk_cb = None
        self.assertEqual(self.dl.run(self.model, self.root)["state"], "done")

    def test_one_download_at_a_time(self):
        gate = threading.Event()
        self.hub.chunk_cb = lambda i: gate.wait(5)
        self.assertTrue(self.dl.start(self.model, self.root))
        self.assertFalse(self.dl.start(self.model, self.root))
        self.assertTrue(self.dl.busy())
        gate.set()
        self.dl._thread.join(10)
        self.assertEqual(self.dl.status("furry")["state"], "done")
        self.assertEqual(self.dl.status("anime")["state"], "idle")

    def test_unexpected_error_message_has_no_details(self):
        self.hub.raise_exc = ValueError(f"oops {self.tmp.name}")
        with self.assertLogs("mbu.tagger", "ERROR") as logs:
            st = self.dl.run(self.model, self.root)
        self.assertEqual(st["message"], store.MSG_FAILED)
        self.assertEqual(logs.output, ["ERROR:mbu.tagger:Model download failed: ValueError"])

    def test_refuses_unexpected_file_types(self):
        bad = make_model({"code.py": b"print(1)"})
        hub = FakeHub({"code.py": b"print(1)"}, bad)
        st = store.Downloader(UA, session_factory=hub.session).run(bad, self.root)
        self.assertEqual(st["message"], store.MSG_FAILED)
        self.assertEqual(hub.requests, [])


class CancelKindTest(unittest.TestCase):
    def test_cancel_only_its_own_kind(self):
        import threading
        import time
        d = store.Downloader("test")
        d._thread = threading.Thread(target=time.sleep, args=(1,))
        d._thread.start()
        d._kind = "anime"
        self.assertEqual(d.running_kind(), "anime")
        d.cancel("furry")
        self.assertFalse(d._cancel.is_set())
        d.cancel("anime")
        self.assertTrue(d._cancel.is_set())
        d._thread.join()
        self.assertIsNone(d.running_kind())


if __name__ == "__main__":
    unittest.main()
