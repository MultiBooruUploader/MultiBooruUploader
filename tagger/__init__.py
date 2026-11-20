"""Local auto-tagging: the Auto-Tag button's back end.

Plain Python, no Flask. The heavy libraries (ONNX Runtime, numpy, Pillow, pyvips) are only
ever imported inside the worker process (tagger/worker.py), never by the app itself, so the
app starts and posts as usual when they're missing.
"""
