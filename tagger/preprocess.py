"""Image -> model input, per model. Runs only in the worker process (it imports numpy, Pillow
and pyvips).

EVA02 (WD v3): as SmilingWolf's reference code: first frame, transparency on white, padded to
a white square, bicubic to the model's size, BGR, values 0-255.

Hydra 3.5: the parts marked "Adapted from Hydra" are adapted from RedRocket's Hydra
(https://huggingface.co/RedRocket/Hydra, hydra/image.py and hydra/model.py),
Copyright RedRocket, licensed under the Apache License, Version 2.0
(https://www.apache.org/licenses/LICENSE-2.0; a copy is in LICENSE-Apache-2.0.txt in this
folder). Changes: rewritten for this model's settings
(MKS2013 resize in linear light, white background, 16-pixel patches, at most 1024 of them)
with pyvips and numpy only, without PyTorch. Checked against Hydra's own pipeline: identical
pixels, scores and tags on 20 test images.
"""
from __future__ import annotations

import io
import sys
from math import ceil
from pathlib import Path

import numpy as np

# Images with more pixels than this are refused (as Pillow's decompression-bomb check does).
MAX_PIXELS = 178_956_970


class UnreadableImage(Exception):
    """The image couldn't be decoded, or is too large."""


def image_format(data: bytes) -> str:
    """PNG, JPEG, WEBP or GIF, from the file's first bytes. Anything else is refused before
    any decoder sees it, so only these four formats' decoders are ever used."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "GIF"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    raise UnreadableImage("not PNG, JPEG, WebP or GIF")


# ---------------------------------------------------------------------- EVA02 (WD v3)
def wd_input(data: bytes, size: int) -> np.ndarray:
    """(1, size, size, 3) float32, BGR, 0-255."""
    from PIL import Image
    fmt = image_format(data)
    try:
        img = Image.open(io.BytesIO(data), formats=[fmt])
        img.seek(0)  # first frame of an animation
        img = img.convert("RGBA")
    except Exception as exc:  # noqa: BLE001  (any decoder error means "can't read it")
        raise UnreadableImage(type(exc).__name__) from None
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    bg.alpha_composite(img)
    img = bg.convert("RGB")
    side = max(img.size)
    square = Image.new("RGB", (side, side), (255, 255, 255))
    square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    square = square.resize((size, size), Image.BICUBIC)
    x = np.asarray(square, dtype=np.float32)[:, :, ::-1]
    return np.ascontiguousarray(x[None])


# ---------------------------------------------------------------------- Hydra 3.5
PATCH = 16
MAX_SEQ = 1024
GAP = 3.0
BACKGROUND = 255


# Adapted from Hydra (hydra/image.py): sRGB <-> 16-bit linear lookup tables.
def _srgb_to_rgb16(c: int) -> int:
    v = (c * 257) / 12.92 if c <= 10 else (((c + 14.025) / 269.025) ** 2.4) * 65535
    return round(v)


def _rgb16_to_srgb(c: int) -> int:
    v = c * (12.92 / 257) if c <= 205 else ((c / 65535.0) ** (1.0 / 2.4) * 269.025) - 14.025
    return round(v)


# pyvips's Python code ships with the app (PyPI has no wheel for it, only a source archive
# whose install runs setup.py); its compiled half, pyvips-binary, is installed as a wheel.
VENDOR = Path(__file__).resolve().parent / "vendor"


def _pyvips():
    """The app's own copy of pyvips, ahead of any other installed one."""
    if sys.path[:1] != [str(VENDOR)]:
        sys.path.insert(0, str(VENDOR))
    import pyvips
    return pyvips


_LUTS = None


def _luts():
    global _LUTS
    if _LUTS is None:
        pyvips = _pyvips()
        _LUTS = (pyvips.Image.new_from_array(np.array(
                     [_srgb_to_rgb16(c) for c in range(256)], dtype=np.uint16)),
                 pyvips.Image.new_from_array(np.array(
                     [_rgb16_to_srgb(c) for c in range(65536)], dtype=np.uint8)))
    return _LUTS


# Adapted from Hydra (hydra/model.py get_image_size_for_seq, max_ratio 1.0).
def size_for_seq(h: int, w: int, patch: int = PATCH, max_seq: int = MAX_SEQ,
                 eps: float = 1e-5) -> tuple[int, int]:
    """The largest patch grid of at most max_seq patches that never enlarges the image."""
    max_ratio = 1.0
    max_py, max_px = int(max(h // patch, 1)), int(max(w // patch, 1))
    if max_py * max_px <= max_seq:
        return max_py * patch, max_px * patch

    def grid(ratio: float) -> tuple[int, int]:
        return (min(ceil(h * ratio / patch), max_py),
                min(ceil(w * ratio / patch), max_px))

    py, px = grid(eps)
    if py * px > max_seq:
        raise UnreadableImage("too large")
    ratio = eps
    while max_ratio - ratio >= eps:
        mid = (ratio + max_ratio) / 2.0
        mpy, mpx = grid(mid)
        if mpy * mpx > max_seq:
            max_ratio = mid
            continue
        ratio, py, px = mid, mpy, mpx
        if mpy * mpx == max_seq:
            break
    return py * patch, px * patch


# Adapted from Hydra (hydra/image.py _open_profile and open_srgb, hydra/model.py open_image).
def hydra_pixels(data: bytes) -> np.ndarray:
    """(h, w, 3) uint8 sRGB: colour-managed, flattened on white, resized in linear light."""
    pyvips = _pyvips()
    pyvips.cache_set_max(0)
    loader = {"PNG": "pngload_buffer", "JPEG": "jpegload_buffer", "GIF": "gifload_buffer",
              "WEBP": "webpload_buffer"}[image_format(data)]
    try:
        img = getattr(pyvips.Image, loader)(data)
        if img.width * img.height > MAX_PIXELS:
            raise UnreadableImage("too large")
        rotated = False
        if img.get_typeof("orientation"):
            o = img.get("orientation")
            rotated = isinstance(o, int) and 5 <= o <= 8
        size = (img.height, img.width) if not rotated else (img.width, img.height)
        target = size_for_seq(*size)
        resize = None if target == size else (target if not rotated else (target[1], target[0]))
        img = img.icc_transform("srgb", embedded=True, intent="relative",
                                black_point_compensation=True, depth=8)
        if img.hasalpha():
            img = img.flatten(background=BACKGROUND)
        if resize is not None:
            lut_in, lut_out = _luts()
            img = img.maplut(lut_in)
            img = img.resize(resize[1] / img.width, vscale=resize[0] / img.height,
                             kernel="mks2013", gap=GAP)
            img = img.maplut(lut_out)
        img = img.autorot()
        out = np.asarray(img)
    except pyvips.Error as exc:
        raise UnreadableImage(type(exc).__name__) from None
    if out.ndim != 3 or out.shape[2] != 3 or out.shape[:2] != target or out.dtype != np.uint8:
        raise UnreadableImage("unexpected format")
    return out


def resize_pos_embed(table: np.ndarray, h: int, w: int) -> np.ndarray:
    """(16, 16, C) -> (h, w, C), bilinear with antialias: Pillow's filter, which PyTorch's
    antialiased bilinear was ported from (matches within 0.00004)."""
    from PIL import Image
    if (h, w) == table.shape[:2]:
        return table.astype(np.float32)
    out = np.empty((h, w, table.shape[2]), dtype=np.float32)
    for c in range(table.shape[2]):
        img = Image.fromarray(np.ascontiguousarray(table[..., c], dtype=np.float32), "F")
        out[..., c] = np.asarray(img.resize((w, h), Image.BILINEAR))
    return out


def hydra_inputs(data: bytes, pos_table: np.ndarray) -> dict[str, np.ndarray]:
    """The ONNX export's three inputs: patches (1, 1024, 768) in [-1, 1], pos_embed
    (1, 1024, C) and valid (1, 1024), padded past the image's patches."""
    img = hydra_pixels(data)
    th, tw = img.shape[:2]
    gh, gw = th // PATCH, tw // PATCH
    n = gh * gw
    p = img.reshape(gh, PATCH, gw, PATCH, 3).transpose(0, 2, 1, 3, 4).reshape(n, -1)
    patches = np.zeros((1, MAX_SEQ, PATCH * PATCH * 3), dtype=np.float32)
    patches[0, :n] = p.astype(np.float32) / 127.5 - 1.0
    pos = np.zeros((1, MAX_SEQ, pos_table.shape[2]), dtype=np.float32)
    pos[0, :n] = resize_pos_embed(pos_table, gh, gw).reshape(n, -1)
    valid = (np.arange(MAX_SEQ) < n)[None]
    return {"patches": patches, "pos_embed": pos, "valid": valid}
