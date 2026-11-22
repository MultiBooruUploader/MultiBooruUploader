"""The worker process: loads one model and tags images sent to it, under limits (limits.py).

Started by engine.py as `python -I tagger/worker.py`. It talks over stdin/stdout with
length-prefixed JSON messages (an image follows its message as raw bytes). Anything a library
prints goes to stderr, never into the conversation. Replies carry only an error kind, never a
message or a path. It exits when told, when stdin closes (the app ended), or when the
watchdog finds it over its memory cap.

    app -> worker  {"kind", "model_dir", "threads", "memory_cap", "furry_threshold",
                    "anime_general", "anime_character", "exclude_tags"}
    worker -> app  {"ready": true, "seconds"}  or  {"error": "load" | "memory" | "libraries"}
    app -> worker  {"op": "tag", "size": n}  then n bytes
    worker -> app  {"tags": [...], "seconds"}  or  {"error": "image" | "memory" | "failed"}
    app -> worker  {"op": "quit"}
"""
from __future__ import annotations

import json
import os
import struct
import sys
import time
from pathlib import Path

if __name__ == "__main__":  # run as a script with -I: make the app's folder importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tagger import limits  # stdlib only; nothing heavy yet

MAX_MESSAGE = 1 << 20
MAX_IMAGE = 2 << 30


# ---------------------------------------------------------------------- the conversation
def pack(obj: dict, payload: bytes = b"") -> bytes:
    body = json.dumps(obj, separators=(",", ":")).encode()
    return struct.pack(">I", len(body)) + body + payload


def write_msg(out, obj: dict, payload: bytes = b"") -> None:
    out.write(pack(obj, payload))
    out.flush()


def _read_exact(inp, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = inp.read(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return bytes(buf)


def read_msg(inp, limit: int = MAX_MESSAGE) -> dict:
    """The next message. EOFError when the stream ends; ValueError for a broken one."""
    (n,) = struct.unpack(">I", _read_exact(inp, 4))
    if n > limit:
        raise ValueError("message too long")
    msg = json.loads(_read_exact(inp, n))  # json's errors are ValueErrors
    if not isinstance(msg, dict):
        raise ValueError("not a message")  # noqa: TRY004  (callers treat it as a broken stream)
    return msg


def read_payload(inp, n: int) -> bytes:
    if not 0 <= n <= MAX_IMAGE:
        raise ValueError("bad size")
    return _read_exact(inp, n)


# ---------------------------------------------------------------------- the models
def error_kind(exc: BaseException) -> str:
    """Only what kind of failure it was; the message itself may contain a path."""
    try:
        from tagger.preprocess import UnreadableImage
    except ImportError:  # Auto-Tag's libraries missing or damaged: still say what kind.
        UnreadableImage = ()
    if isinstance(exc, UnreadableImage):
        return "image"
    if isinstance(exc, MemoryError):
        return "memory"
    text = str(exc).lower()
    if "bad alloc" in text or "bad_alloc" in text or "out of memory" in text \
            or "failed to allocate" in text:
        return "memory"
    return "failed"


class Tagger:
    def __init__(self, cfg: dict):
        import csv

        import numpy as np

        from tagger import backend, postprocess
        self.cfg = cfg
        self.kind = cfg["kind"]
        d = Path(cfg["model_dir"])
        self.sess = backend.session(d / "model.onnx", cfg["threads"])
        if self.kind == "anime":
            inp = self.sess.get_inputs()[0]
            self.input_name, self.size = inp.name, int(inp.shape[1])
            with open(d / "selected_tags.csv", encoding="utf-8", newline="") as f:
                self.tags = postprocess.WdTags(list(csv.DictReader(f)))
        else:
            self.pos = np.load(d / "pos_embed.npy", allow_pickle=False).astype(np.float32)
            meta = json.loads((d / "tags.json").read_text(encoding="utf-8"))
            self.tags = postprocess.HydraTags(meta, postprocess.load_presets())

    def tag(self, data: bytes) -> list[dict]:
        from tagger import preprocess
        cfg = self.cfg
        if self.kind == "anime":
            x = preprocess.wd_input(data, self.size)
            probs = self.sess.run(None, {self.input_name: x})[0][0]
            return self.tags.choose(probs.tolist(), cfg["anime_general"],
                                    cfg["anime_character"], cfg["exclude_tags"])
        inputs = preprocess.hydra_inputs(data, self.pos)
        probs = self.sess.run(None, inputs)[0][0]
        return self.tags.choose(probs.tolist(), cfg["furry_threshold"], cfg["exclude_tags"])


# ---------------------------------------------------------------------- main loop
def main() -> int:
    # Keep the real stdout for the conversation; anything printed goes to stderr.
    out = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    inp = sys.stdin.buffer
    try:
        cfg = read_msg(inp)
    except (EOFError, ValueError):
        return 0
    cap = int(cfg.get("memory_cap", limits.MEMORY_CAP))
    limits.limit_self(cap)          # before any library is imported
    limits.start_watchdog(cap)
    started = time.perf_counter()
    try:
        tagger = Tagger(cfg)
    except ImportError:
        write_msg(out, {"error": "libraries"})
        return 1
    except BaseException as exc:  # noqa: BLE001  (report the kind, never the details)
        write_msg(out, {"error": "memory" if error_kind(exc) == "memory" else "load"})
        return 1
    write_msg(out, {"ready": True, "seconds": round(time.perf_counter() - started, 2)})
    while True:
        try:
            msg = read_msg(inp)
        except (EOFError, ValueError):
            return 0
        if msg.get("op") != "tag":
            return 0
        try:
            data = read_payload(inp, int(msg.get("size", -1)))
        except (EOFError, ValueError):
            return 0
        started = time.perf_counter()
        try:
            tags = tagger.tag(data)
        except BaseException as exc:  # noqa: BLE001  (report the kind, never the details)
            write_msg(out, {"error": error_kind(exc)})
            continue
        write_msg(out, {"tags": tags, "seconds": round(time.perf_counter() - started, 2)})


if __name__ == "__main__":
    sys.exit(main())
