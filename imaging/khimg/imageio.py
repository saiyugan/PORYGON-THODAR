"""Image loading and the ONE preprocessing definition shared by training,
evaluation, the notebooks and the Imaging Lab (the app re-implements exactly
these steps in JavaScript; tests compare the two).

Steps for every modality:
1. Decode (PNG/JPEG/BMP; 8- or 16-bit). 16-bit/12-bit X-rays are scaled to
   8 bits with a per-image 0.5-99.5 percentile window.
2. Convert to the model's colour mode (L for chest X-ray, RGB otherwise).
3. Resize the WHOLE image to size x size (bilinear, no crop; aspect ratio is
   not preserved - stated in each model card).
4. Scale to [0, 1] and normalise with the ImageNet mean/std (grey images are
   repeated to 3 channels).
"""
from __future__ import annotations

import numpy as np
from PIL import Image

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def load_uint8(path: str, mode: str) -> np.ndarray:
    im = Image.open(path)
    if im.mode in ("I;16", "I;16B", "I;16L", "I"):
        a = np.asarray(im, dtype=np.float32)
        lo, hi = np.percentile(a, [0.5, 99.5])
        a = np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1) * 255.0
        im = Image.fromarray(a.astype(np.uint8))
    im = im.convert(mode)
    return np.asarray(im)


def resize_uint8(a: np.ndarray, size: int, mask: bool = False) -> np.ndarray:
    im = Image.fromarray(a)
    im = im.resize((size, size), Image.NEAREST if mask else Image.BILINEAR)
    return np.asarray(im)


def to_tensor_array(a_uint8: np.ndarray) -> np.ndarray:
    """HxW or HxWx3 uint8 -> 3xHxW float32 normalised."""
    x = a_uint8.astype(np.float32) / 255.0
    if x.ndim == 2:
        x = np.repeat(x[..., None], 3, axis=2)
    x = (x - MEAN) / STD
    return np.ascontiguousarray(x.transpose(2, 0, 1))
