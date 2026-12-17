"""Train + evaluate a practice U-Net segmentation baseline on a prepared
cache with genuine masks, then export ONNX.

    venv\\Scripts\\python.exe imaging\\scripts\\train_segmentation.py montgomery --size 256 --mode L
    venv\\Scripts\\python.exe imaging\\scripts\\train_segmentation.py isic2016_task1 --size 192 --mode RGB

Masks come only from the datasets (Montgomery lung masks drawn under a
radiologist's supervision; ISIC 2016 Task 1 lesion masks). None are invented.
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from khimg import MODELS_DOC, PROCESSED  # noqa: E402
from khimg.metrics import segmentation_report  # noqa: E402
from khimg.models import UNet  # noqa: E402
from khimg.cards import LICENCES, write_card  # noqa: E402
from train_classifier import to_input  # noqa: E402


def aug_pair(x: torch.Tensor, m: torch.Tensor, rng, flips: bool):
    if flips and rng.random() < 0.5:
        x, m = x.flip(-1), m.flip(-1)
    if flips and rng.random() < 0.5:
        x, m = x.flip(-2), m.flip(-2)
    # small random shift (same for image and mask)
    dy, dx = rng.integers(-8, 9, 2)
    x = torch.roll(x, (int(dy), int(dx)), (-2, -1))
    m = torch.roll(m, (int(dy), int(dx)), (-2, -1))
    return x, m


def dice_loss(logits, target):
    p = torch.sigmoid(logits)
    num = 2 * (p * target).sum((1, 2, 3)) + 1
    den = p.sum((1, 2, 3)) + target.sum((1, 2, 3)) + 1
    return 1 - (num / den).mean()


@torch.no_grad()
def predict(model, X, bs=16):
    model.eval()
    out = []
    for i in range(0, len(X), bs):
        out.append(torch.sigmoid(model(to_input(X[i:i + bs]))) > 0.5)
    return torch.cat(out)[:, 0].numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--size", type=int, default=256)
    ap.add_argument("--mode", default="L")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--patience", type=int, default=8)
    ap.add_argument("--max-minutes", type=float, default=45)
    ap.add_argument("--finalize-only", action="store_true",
                    help="skip training; evaluate/export the best checkpoint already saved (model.pt), e.g. after a run was stopped")
    ap.add_argument("--selected-epoch", type=int, default=0, help="with --finalize-only: epoch of the saved checkpoint (from the run log)")
    a = ap.parse_args()
    torch.manual_seed(2026)
    rng = np.random.default_rng(2026)
    name = f"{a.dataset}_unet_{a.size}"
    local, doc = PROCESSED / "models" / name, MODELS_DOC / name
    local.mkdir(parents=True, exist_ok=True)
    doc.mkdir(parents=True, exist_ok=True)
    d = np.load(PROCESSED / a.dataset / f"cache_{a.size}_{a.mode}.npz")
    X, M, sp = d["X"], d["M"], d["split"]
    tr, va, te = sp == "train", sp == "val", sp == "test"
    flips = a.dataset != "montgomery"  # lungs are not left/right symmetric in a CXR
    model = UNet(3, 16)
    opt = torch.optim.Adam(model.parameters(), lr=a.lr)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, mode="max", patience=3, factor=0.5)
    best, best_ep, log, t0 = -1.0, 0, [], time.time()
    Xtr, Mtr = X[tr], M[tr]
    if a.finalize_only:
        if not (local / "model.pt").exists():
            raise SystemExit("no saved checkpoint to finalize")
        best_ep = a.selected_epoch
    for ep in range(1, 0 if a.finalize_only else a.epochs + 1):
        model.train()
        idx = rng.permutation(len(Xtr))
        tl, n = 0.0, 0
        for i in range(0, len(idx), a.batch):
            j = idx[i:i + a.batch]
            xb = to_input(Xtr[j])
            mb = torch.from_numpy(Mtr[j]).float().unsqueeze(1)
            pairs = [aug_pair(x, m, rng, flips) for x, m in zip(xb, mb)]
            xb = torch.stack([p[0] for p in pairs])
            mb = torch.stack([p[1] for p in pairs])
            opt.zero_grad()
            lo = model(xb)
            loss = F.binary_cross_entropy_with_logits(lo, mb) + dice_loss(lo, mb)
            loss.backward()
            opt.step()
            tl += float(loss) * len(j)
            n += len(j)
        rv = segmentation_report(predict(model, X[va]), M[va])
        sched.step(rv["dice"]["mean"])
        log.append({"epoch": ep, "train_loss": tl / n, "val_dice": rv["dice"]["mean"], "val_iou": rv["iou"]["mean"],
                    "minutes": (time.time() - t0) / 60})
        print(json.dumps(log[-1]), flush=True)
        if rv["dice"]["mean"] > best:
            best, best_ep = rv["dice"]["mean"], ep
            torch.save(model.state_dict(), local / "model.pt")
        elif ep - best_ep >= a.patience:
            print("early stop", flush=True)
            break
        if (time.time() - t0) / 60 > a.max_minutes:
            print("time budget reached", flush=True)
            break
    model.load_state_dict(torch.load(local / "model.pt"))
    pt = predict(model, X[te])
    rep = segmentation_report(pt, M[te])
    rep.update({"model": name, "selected_epoch": best_ep, "selection_metric": "val mean Dice",
                "split_counts": {"train": int(tr.sum()), "val": int(va.sum()), "test": int(te.sum())},
                "threshold": 0.5})
    (doc / "metrics.json").write_text(json.dumps(rep, indent=2))
    (local / "metrics.json").write_text(json.dumps(rep, indent=2))
    if a.finalize_only:
        rep["note"] = ("training run stopped by the user before its own stopping rule; this is the best checkpoint by "
                       "validation Dice saved during that run (selected_epoch from the run log)")
        (doc / "metrics.json").write_text(json.dumps(rep, indent=2))
        (local / "metrics.json").write_text(json.dumps(rep, indent=2))
    for path in ((doc / "training_log.csv", local / "training_log.csv") if log else ()):
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(log[0]))
            w.writeheader()
            w.writerows(log)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    sel = np.where(te)[0][:6]
    fig, axes = plt.subplots(1, len(sel), figsize=(2.4 * len(sel), 2.8))
    for ax, i in zip(np.atleast_1d(axes), sel):
        img = X[i] if X[i].ndim == 3 else np.repeat(X[i][..., None], 3, 2)
        p = predict(model, X[i:i + 1])[0]
        ov = img.copy()
        ov[p & ~M[i]] = [230, 60, 60]     # false positive
        ov[~p & M[i]] = [60, 120, 230]    # missed
        ov[p & M[i]] = (0.5 * ov[p & M[i]] + 0.5 * np.array([60, 200, 120])).astype(np.uint8)
        ax.imshow(ov)
        ax.axis("off")
    fig.suptitle("green = agreement, red = extra, blue = missed (held-out test)", fontsize=8)
    fig.tight_layout()
    fig.savefig(local / "overlays.png", dpi=110)
    plt.close(fig)
    model.eval()
    dummy = to_input(X[te][:1])
    torch.onnx.export(model, dummy, str(local / "model.onnx"), input_names=["input"], output_names=["mask_logits"],
                      dynamic_axes={"input": {0: "n"}}, opset_version=17, dynamo=False)
    import onnxruntime as ort
    sess = ort.InferenceSession(str(local / "model.onnx"), providers=["CPUExecutionProvider"])
    xb = to_input(X[te][:4])
    with torch.no_grad():
        ref = model(xb).numpy()
    chk = {"max_abs_diff_logits": float(np.abs(sess.run(None, {"input": xb.numpy()})[0] - ref).max())}
    (doc / "onnx_check.json").write_text(json.dumps(chk, indent=2))
    (local / "model_meta.json").write_text(json.dumps({"name": name, "dataset": a.dataset, "task": "segmentation",
                                                       "input_size": a.size, "colour_mode": a.mode, "threshold": 0.5,
                                                       "mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225],
                                                       "licence": LICENCES.get(a.dataset, ""), "trained_at": time.strftime("%Y-%m-%d %H:%M")}))
    cfg = {"model": name, "architecture": "U-Net, 4 levels, 16 base channels, from scratch", "size": a.size,
           "mode": a.mode, "loss": "BCE + soft Dice", "optimizer": "Adam", "lr": a.lr, "batch": a.batch,
           "augmentation": "random shift +-8 px" + (" + flips" if flips else ""), "seed": 2026, "device": "cpu",
           "torch": torch.__version__, "python": platform.python_version(),
           "train_minutes": round((time.time() - t0) / 60, 1) if not a.finalize_only else "see run log (stopped run)",
           "finalized_from_checkpoint": bool(a.finalize_only)}
    (doc / "config.json").write_text(json.dumps(cfg, indent=2))
    write_card(doc, local, name, a.dataset, rep, dict(cfg, weights_local_path=str(local).replace(str(Path.home()), "~")))
    print(json.dumps({"test": {"dice": rep["dice"]["mean"], "iou": rep["iou"]["mean"]}, "onnx": chk}), flush=True)


if __name__ == "__main__":
    main()
