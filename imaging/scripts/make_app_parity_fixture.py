"""Reference outputs for the Imaging Lab parity test (app JS vs Python).

Makes ONE synthetic image (gradients, shapes and noise - no patient data) and,
for every model in the models folder, records what Python produces with the
training preprocessing (khimg.imageio) and onnxruntime on the CPU:
  classification -> softmax probabilities
  segmentation   -> fraction of pixels above the model threshold
The desktop e2e test loads the same image in the packaged app and compares.

    python imaging/scripts/make_app_parity_fixture.py <out_dir> [models_dir]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from khimg import PROCESSED  # noqa: E402
from khimg.imageio import load_uint8, resize_uint8, to_tensor_array  # noqa: E402


def synthetic_image(path: Path, w: int = 317, h: int = 263) -> None:
    rng = np.random.default_rng(2026)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    r = 120 + 90 * np.sin(x / 23.0) * np.cos(y / 31.0)
    g = 255 * x / w
    b = 255 * y / h
    d = np.hypot(x - w * 0.6, y - h * 0.45)
    r = np.where(d < 60, 240, r)
    g = np.where((x > 30) & (x < 110) & (y > 40) & (y < 120), 30, g)
    img = np.stack([r, g, b], -1) + rng.normal(0, 12, (h, w, 3))
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").save(path)


def main():
    out = Path(sys.argv[1]).resolve()
    models = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else PROCESSED / "models"
    out.mkdir(parents=True, exist_ok=True)
    img = out / "parity_synthetic.png"
    synthetic_image(img)
    ref = {"image": img.name, "note": "synthetic image; no patient data", "models": {}}
    for folder in sorted(p for p in models.iterdir() if (p / "model.onnx").exists() and (p / "model_meta.json").exists()):
        meta = json.loads((folder / "model_meta.json").read_text())
        size, mode = int(meta["input_size"]), meta.get("colour_mode", "RGB")
        a = resize_uint8(load_uint8(str(img), mode), size)
        x = to_tensor_array(a)[None]
        sess = ort.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])
        outs = sess.run(None, {sess.get_inputs()[0].name: x})
        if meta.get("task") == "segmentation":
            p = 1 / (1 + np.exp(-outs[0][0, 0]))
            ref["models"][folder.name] = {"task": "segmentation", "area_fraction": float((p > meta.get("threshold", 0.5)).mean()),
                                          "mean_prob": float(p.mean()), "max_prob": float(p.max())}
        else:
            z = outs[0][0] - outs[0][0].max()
            pr = np.exp(z) / np.exp(z).sum()
            ref["models"][folder.name] = {"task": "classification", "probs": [float(v) for v in pr], "top": int(pr.argmax())}
    (out / "parity_expected.json").write_text(json.dumps(ref, indent=2))
    print(json.dumps({k: (v.get("top"), v.get("area_fraction")) for k, v in ref["models"].items()}))


if __name__ == "__main__":
    main()
