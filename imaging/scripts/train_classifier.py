"""Train + evaluate a practice classification baseline (ResNet-18 transfer
learning) on a prepared cache, then export ONNX for the Imaging Lab.

    venv\\Scripts\\python.exe imaging\\scripts\\train_classifier.py cxr_tb --size 224 --mode L --epochs 15
    ... pad_ufes_20 --size 224 --mode RGB ;  ... sipakmed --size 128 --mode RGB

Outputs
  ~/khacks-data/imaging_processed/models/<name>/   (LOCAL: weights, ONNX, CAM images)
      model.pt  model.onnx  cam_examples.png  confusion_matrix.png  training_log.csv
  imaging/models/<name>/  (project: no images, no ids)
      metrics.json  config.json  model_card.md  training_log.csv  onnx_check.json
Not a medical device. Practice baseline only.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torchvision.transforms.v2 as T

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from khimg import MODELS_DOC, PROCESSED  # noqa: E402
from khimg.datasets import CXR_CLASSES, PAD_CLASSES, SIPAKMED_CLASSES  # noqa: E402
from khimg.imageio import MEAN, STD  # noqa: E402
from khimg.metrics import classification_report  # noqa: E402
from khimg.models import ClassifierWithFeatures, build_classifier, cam  # noqa: E402
from khimg.cards import LICENCES, write_card  # noqa: E402

CLASSES = {"cxr_tb": CXR_CLASSES, "pad_ufes_20": PAD_CLASSES, "sipakmed": SIPAKMED_CLASSES}
AUG = {
    "cxr_tb": T.Compose([T.RandomAffine(degrees=7, translate=(0.05, 0.05), scale=(0.93, 1.07)),
                         T.ColorJitter(brightness=0.15, contrast=0.15)]),
    "pad_ufes_20": T.Compose([T.RandomHorizontalFlip(), T.RandomVerticalFlip(),
                              T.RandomAffine(degrees=30, scale=(0.85, 1.15)),
                              T.ColorJitter(0.15, 0.15, 0.1, 0.02)]),
    "sipakmed": T.Compose([T.RandomHorizontalFlip(), T.RandomVerticalFlip(), T.RandomRotation(90),
                           T.ColorJitter(0.1, 0.1, 0.1, 0.02)]),
}


def to_input(X: np.ndarray) -> torch.Tensor:
    """uint8 N x H x W (x3) -> float N x 3 x H x W normalised (same as khimg.imageio)."""
    t = torch.from_numpy(X).float() / 255.0
    if t.ndim == 3:
        t = t.unsqueeze(-1).repeat(1, 1, 1, 3)
    t = t.permute(0, 3, 1, 2)
    return (t - torch.tensor(MEAN).view(1, 3, 1, 1)) / torch.tensor(STD).view(1, 3, 1, 1)


def batches(X, y, bs, aug=None, shuffle=False, rng=None):
    idx = rng.permutation(len(X)) if shuffle else np.arange(len(X))
    for i in range(0, len(idx), bs):
        j = idx[i:i + bs]
        xb = torch.from_numpy(X[j])
        if xb.ndim == 3:
            xb = xb.unsqueeze(1)
        else:
            xb = xb.permute(0, 3, 1, 2)
        if aug is not None:
            xb = torch.stack([aug(im) for im in xb])
        xb = xb.permute(0, 2, 3, 1).numpy()
        if xb.shape[-1] == 1:
            xb = xb[..., 0]
        yield to_input(xb), torch.from_numpy(y[j]).long()


@torch.no_grad()
def predict(model, X, bs=64):
    model.eval()
    out = []
    for xb, _ in batches(X, np.zeros(len(X), int), bs):
        out.append(torch.softmax(model(xb), 1))
    return torch.cat(out).numpy()


def score(rep, k):
    return rep["auroc"] if k == 2 else rep["macro_f1"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--size", type=int, default=224)
    ap.add_argument("--mode", default="RGB")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--patience", type=int, default=4)
    ap.add_argument("--max-minutes", type=float, default=60)
    ap.add_argument("--name", default=None)
    ap.add_argument("--no-pretrained", action="store_true", help="tests only")
    ap.add_argument("--cache-dataset", default=None, help="read the cache of another dataset id (tests)")
    a = ap.parse_args()
    torch.manual_seed(2026)
    torch.set_num_threads(max(1, torch.get_num_threads()))
    rng = np.random.default_rng(2026)
    names = CLASSES[a.dataset]
    k = len(names)
    name = a.name or f"{a.dataset}_resnet18_{a.size}"
    local = PROCESSED / "models" / name
    doc = MODELS_DOC / name
    local.mkdir(parents=True, exist_ok=True)
    doc.mkdir(parents=True, exist_ok=True)
    d = np.load(PROCESSED / (a.cache_dataset or a.dataset) / f"cache_{a.size}_{a.mode}.npz")
    X, y, sp = d["X"], d["y"], d["split"]
    tr, va, te = (sp == "train"), (sp == "val"), (sp == "test")
    counts = np.bincount(y[tr], minlength=k)
    weights = torch.tensor(len(y[tr]) / (k * np.maximum(counts, 1)), dtype=torch.float32)
    model = build_classifier(k, pretrained=not a.no_pretrained)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.epochs)
    lossf = nn.CrossEntropyLoss(weight=weights)
    best, best_ep, log, t0 = -1.0, -1, [], time.time()
    for ep in range(1, a.epochs + 1):
        model.train()
        tl, n = 0.0, 0
        for xb, yb in batches(X[tr], y[tr], a.batch, AUG[a.dataset], True, rng):
            opt.zero_grad()
            loss = lossf(model(xb), yb)
            loss.backward()
            opt.step()
            tl += float(loss) * len(yb)
            n += len(yb)
        sched.step()
        pv = predict(model, X[va])
        rv = classification_report(y[va], pv, names, n_boot=0)
        s = score(rv, k)
        log.append({"epoch": ep, "train_loss": tl / n, "val_accuracy": rv["accuracy"], "val_macro_f1": rv["macro_f1"],
                    "val_auroc": rv.get("auroc", rv.get("auroc_macro_ovr")), "minutes": (time.time() - t0) / 60})
        print(json.dumps(log[-1]), flush=True)
        if s > best:
            best, best_ep = s, ep
            torch.save(model.state_dict(), local / "model.pt")
        elif ep - best_ep >= a.patience:
            print("early stop", flush=True)
            break
        if (time.time() - t0) / 60 > a.max_minutes:
            print("time budget reached", flush=True)
            break
    model.load_state_dict(torch.load(local / "model.pt"))
    pt = predict(model, X[te])
    rep = classification_report(y[te], pt, names)
    rep.update({"model": name, "selected_epoch": best_ep, "selection_metric": "val AUROC" if k == 2 else "val macro-F1",
                "split_counts": {"train": int(tr.sum()), "val": int(va.sum()), "test": int(te.sum())},
                "test_set": "held-out, group-aware split; never used for training or model selection"})
    (doc / "metrics.json").write_text(json.dumps(rep, indent=2))
    (local / "metrics.json").write_text(json.dumps(rep, indent=2))
    import csv
    for path in (doc / "training_log.csv", local / "training_log.csv"):
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(log[0]))
            w.writeheader()
            w.writerows(log)
    # figures (local only: CAM overlays are derived from dataset images)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cm = np.array(rep["confusion_matrix"])
    fig, ax = plt.subplots(figsize=(1.2 * k + 2, 1.2 * k + 1.5))
    ax.imshow(cm, cmap="Blues")
    for i in range(k):
        for j in range(k):
            ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
    ax.set_xticks(range(k), names, rotation=45, ha="right")
    ax.set_yticks(range(k), names)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(f"{name} - held-out test (n={len(pt)})")
    fig.tight_layout()
    fig.savefig(doc / "confusion_matrix.png", dpi=120)
    fig.savefig(local / "confusion_matrix.png", dpi=120)
    plt.close(fig)
    wrapped = ClassifierWithFeatures(model).eval()
    sel = np.concatenate([np.where(te & (y == c))[0][:2] for c in range(k)])[:8]
    fig, axes = plt.subplots(2, len(sel), figsize=(2.2 * len(sel), 4.6))
    for col, i in enumerate(sel):
        xb = to_input(X[i:i + 1])
        with torch.no_grad():
            logits, feat = wrapped(xb)
        p = torch.softmax(logits, 1)[0]
        c = int(p.argmax())
        hm = cam(feat, model.fc.weight.detach(), c).numpy()
        img = X[i] if X[i].ndim == 3 else np.repeat(X[i][..., None], 3, 2)
        hm_up = np.kron(hm, np.ones((img.shape[0] // hm.shape[0], img.shape[1] // hm.shape[1])))
        axes[0, col].imshow(img)
        axes[0, col].set_title(f"true {names[y[i]]}", fontsize=7)
        axes[1, col].imshow(img)
        axes[1, col].imshow(hm_up, cmap="jet", alpha=0.4)
        axes[1, col].set_title(f"pred {names[c]} {p[c]:.2f}", fontsize=7)
        for r in (0, 1):
            axes[r, col].axis("off")
    fig.suptitle("CAM (= Grad-CAM for GAP+linear head). A heatmap is not proof the model is medically right.", fontsize=8)
    fig.tight_layout()
    fig.savefig(local / "cam_examples.png", dpi=110)
    plt.close(fig)
    # ONNX export + numerical check
    dummy = to_input(X[te][:1])
    torch.onnx.export(wrapped, dummy, str(local / "model.onnx"), input_names=["input"],
                      output_names=["logits", "features"], dynamic_axes={"input": {0: "n"}}, opset_version=17,
                      dynamo=False)
    import onnxruntime as ort
    sess = ort.InferenceSession(str(local / "model.onnx"), providers=["CPUExecutionProvider"])
    xb = to_input(X[te][:8])
    o = sess.run(None, {"input": xb.numpy()})
    with torch.no_grad():
        tl_, tf_ = wrapped(xb)
    chk = {"max_abs_diff_logits": float(np.abs(o[0] - tl_.numpy()).max()),
           "max_abs_diff_features": float(np.abs(o[1] - tf_.numpy()).max()), "images": int(len(xb))}
    (doc / "onnx_check.json").write_text(json.dumps(chk, indent=2))
    lab = {"name": name, "dataset": a.dataset, "classes": names, "input_size": a.size, "colour_mode": a.mode,
           "mean": MEAN.tolist(), "std": STD.tolist(), "fc_weight": model.fc.weight.detach().numpy().tolist(),
           "fc_bias": model.fc.bias.detach().numpy().tolist(),
           "licence": LICENCES.get(a.dataset, ""), "trained_at": time.strftime("%Y-%m-%d %H:%M"), "task": "classification",
           "preprocessing": "decode; 16-bit -> 8-bit with 0.5-99.5 percentile window; convert to colour mode; "
                            "resize whole image to size x size (bilinear); /255; ImageNet mean/std; grey -> 3 channels"}
    (local / "model_meta.json").write_text(json.dumps(lab))
    cfg = {"model": name, "architecture": "torchvision resnet18, ImageNet weights, new linear head",
           "dataset": a.dataset, "size": a.size, "mode": a.mode, "epochs_max": a.epochs, "batch": a.batch,
           "lr": a.lr, "optimizer": "AdamW wd 1e-4, cosine schedule", "loss": "class-weighted cross-entropy",
           "class_weights": weights.tolist(), "augmentation": str(AUG[a.dataset]), "seed": 2026,
           "device": "cpu", "torch": torch.__version__, "python": platform.python_version(),
           "threads": torch.get_num_threads(), "train_minutes": round((time.time() - t0) / 60, 1),
           "weights_local_path": str(local).replace(str(Path.home()), "~")}
    (doc / "config.json").write_text(json.dumps(cfg, indent=2))
    write_card(doc, local, name, a.dataset, rep, cfg)
    print(json.dumps({"test": {k_: rep.get(k_) for k_ in ("accuracy", "macro_f1", "auroc", "auroc_macro_ovr")},
                      "onnx": chk}), flush=True)


if __name__ == "__main__":
    main()
