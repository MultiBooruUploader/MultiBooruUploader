"""The engine behind the models: ONNX Runtime, CPU only in this version. Imported only in the
worker process."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# The libraries each kind needs (import names). pyvips's Python code ships with the app
# (tagger/vendor); _libvips is its compiled half, from pyvips-binary.
NEEDS = {"anime": ("onnxruntime", "numpy", "PIL"),
         "furry": ("onnxruntime", "numpy", "PIL", "cffi", "_libvips")}


def missing_libraries(kind: str) -> list[str]:
    """Cheap check, without importing anything."""
    return [name for name in NEEDS[kind] if importlib.util.find_spec(name) is None]


# ONNX Runtime's Windows build needs the Microsoft Visual C++ runtime. Python itself brings
# only part of it (vcruntime140*.dll), not these.
WINDOWS_RUNTIME = ("msvcp140.dll", "msvcp140_1.dll")
_runtime_ok: bool | None = None


def windows_runtime_missing(site_packages: Path | None = None) -> bool:
    """True on Windows when ONNX Runtime couldn't load for lack of the Visual C++ runtime.
    Checked once: the DLLs are looked for next to ONNX Runtime (in `site_packages`, Auto-Tag's
    environment, or else this Python's), then loaded the way Windows would load them for it.
    Works before ONNX Runtime is installed, too: it doesn't bring these DLLs itself."""
    global _runtime_ok
    if sys.platform != "win32":
        return False
    if _runtime_ok is None:
        import ctypes
        if site_packages is not None:
            here = site_packages / "onnxruntime" / "capi"
        else:
            spec = importlib.util.find_spec("onnxruntime")
            here = Path(spec.origin).parent / "capi" if spec and spec.origin else None
        ok = True
        for name in WINDOWS_RUNTIME:
            if here is not None and (here / name).exists():
                continue
            try:
                ctypes.WinDLL(name)
            except OSError:
                ok = False
        _runtime_ok = ok
    return not _runtime_ok


def session(path: Path, threads: int):
    import onnxruntime as ort
    ort.disable_telemetry_events()  # Windows builds can otherwise send usage events
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    so.log_severity_level = 3  # errors only
    # Idle threads sleep instead of spinning: gentler on laptops, at a small cost in speed.
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])
