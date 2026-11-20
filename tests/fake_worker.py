"""A stand-in for tagger/worker.py in the engine tests: the same conversation, no model.

What it does is chosen by the file mode.txt in the model folder the engine sends:
ok, load_error, load_memory, slow_load, slow_run (1 s per run), crash, hang, image,
memory_exit, failed.
Each reply's tags carry the process id, so a test can tell whether a new worker started.
"""
import json
import os
import struct
import sys
import time
from pathlib import Path


def write(out, obj):
    body = json.dumps(obj).encode()
    out.write(struct.pack(">I", len(body)) + body)
    out.flush()


def read_exact(inp, n):
    buf = b""
    while len(buf) < n:
        chunk = inp.read(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return buf


def read(inp):
    (n,) = struct.unpack(">I", read_exact(inp, 4))
    return json.loads(read_exact(inp, n))


def main():
    out, inp = sys.stdout.buffer, sys.stdin.buffer
    try:
        cfg = read(inp)
    except EOFError:
        return 0
    mode = (Path(cfg["model_dir"]) / "mode.txt").read_text().strip()
    if mode == "load_error":
        write(out, {"error": "load"})
        return 1
    if mode == "load_memory":
        write(out, {"error": "memory"})
        return 1
    if mode == "slow_load":
        time.sleep(30)
    write(out, {"ready": True, "seconds": 0.0})
    while True:
        try:
            msg = read(inp)
        except EOFError:
            return 0
        if msg.get("op") != "tag":
            return 0
        data = read_exact(inp, msg["size"])
        if mode == "crash":
            os._exit(3)
        if mode == "memory_exit":
            os._exit(86)
        if mode == "hang":
            time.sleep(30)
        if mode == "slow_run":
            time.sleep(1)
        if mode in ("image", "failed"):
            write(out, {"error": mode})
            continue
        write(out, {"tags": [{"name": f"pid_{os.getpid()}", "category": "general",
                              "score": 1.0},
                             {"name": f"bytes_{len(data)}", "category": "general",
                              "score": 0.5},
                             {"name": f"threads_{cfg['threads']}", "category": "general",
                              "score": 0.4},
                             {"name": f"env_{os.environ.get('OMP_NUM_THREADS')}",
                              "category": "general", "score": 0.3}],
                    "seconds": 0.01})


if __name__ == "__main__":
    sys.exit(main())
