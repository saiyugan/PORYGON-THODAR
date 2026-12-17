"""Image and annotation QC, split creation and resized caches.

Aggregate QC reports (no file names, no patient ids) go to
imaging/data/reports/<ds>_qc.json in the project; detailed per-file QC and the
caches stay in ~/khacks-data/imaging_processed/<ds>/ on the laptop.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image
from sklearn.model_selection import StratifiedGroupKFold

from . import PROCESSED, PROJECT, REPORTS
from .imageio import load_uint8, resize_uint8

sys.path.insert(0, str(PROJECT / "data" / "scripts"))
from qc_aggregate import find_violations  # noqa: E402


def _ahash(a: np.ndarray) -> str:
    g = np.asarray(Image.fromarray(a).convert("L").resize((16, 16), Image.BILINEAR), dtype=np.float32)
    return hashlib.sha1((g > g.mean()).tobytes()).hexdigest()


def run_qc(ds: str, idx: pd.DataFrame, mode: str) -> tuple[dict, pd.DataFrame]:
    rows = []
    mask_cols = [c for c in ("mask", "mask_left", "mask_right") if c in idx]
    for _, r in idx.iterrows():
        info = {"path": r.path, "ok": False, "w": None, "h": None, "fmt": None, "bit_mode": None,
                "sha256": None, "ahash": None, "mask_ok": None, "mask_empty": None}
        if r.path is None or not Path(r.path).exists():
            info["error"] = "missing file"
            rows.append(info)
            continue
        try:
            raw = Path(r.path).read_bytes()
            info["sha256"] = hashlib.sha256(raw).hexdigest()
            with Image.open(r.path) as im:
                info.update(w=im.width, h=im.height, fmt=im.format, bit_mode=im.mode)
                im.load()
            a = load_uint8(r.path, mode)
            info["ahash"] = _ahash(a)
            info["ok"] = True
        except Exception as exc:  # corrupt / undecodable
            info["error"] = f"{type(exc).__name__}"
        if mask_cols and info["ok"]:
            oks, empties = [], []
            for c in mask_cols:
                mp = r.get(c)
                if not mp or not Path(mp).exists():
                    oks.append(False)
                    continue
                m = np.asarray(Image.open(mp).convert("L"))
                oks.append(m.shape == (info["h"], info["w"]) and set(np.unique(m)).issubset({0, 1, 255}))
                empties.append(not (m > 0).any())
            info["mask_ok"] = all(oks)
            info["mask_empty"] = any(empties) if empties else None
        rows.append(info)
    q = pd.DataFrame(rows)
    full = idx.reset_index(drop=True).join(q.drop(columns=["path"]))
    ok = full[full.ok]
    dims = ok[["w", "h"]].astype(float)
    rep = {
        "dataset_id": ds, "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "images_indexed": int(len(full)), "images_decoded_ok": int(full.ok.sum()),
        "corrupt_or_missing_count": int((~full.ok).sum()),
        "exact_duplicate_files_count": int(ok.sha256.duplicated().sum()),
        "near_duplicate_pixel_hash_count": int(ok.ahash.duplicated().sum()),
        "formats": {str(k): int(v) for k, v in ok.fmt.value_counts().items()},
        "pixel_modes": {str(k): int(v) for k, v in ok.bit_mode.value_counts().items()},
        "width_px": {"min": int(dims.w.min()), "median": float(dims.w.median()), "max": int(dims.w.max())} if len(ok) else None,
        "height_px": {"min": int(dims.h.min()), "median": float(dims.h.median()), "max": int(dims.h.max())} if len(ok) else None,
        "groups_count": int(full.group.nunique()),
        "images_per_group": {"max": int(full.group.value_counts().max()), "mean": float(full.group.value_counts().mean())},
    }
    if full.label_name.notna().any():
        rep["class_counts"] = {str(k): int(v) for k, v in full.label_name.value_counts().items()}
        rep["missing_label_count"] = int(full.label_name.isna().sum())
        cc = full.label_name.value_counts()
        rep["imbalance_ratio_max_to_min"] = float(cc.max() / cc.min())
    if mask_cols:
        rep["mask_present_and_aligned_count"] = int(full.mask_ok.fillna(False).astype(bool).sum())
        rep["mask_missing_or_misaligned_count"] = int((full.ok & ~full.mask_ok.fillna(False).astype(bool)).sum())
        rep["mask_empty_count"] = int(full.mask_empty.fillna(False).astype(bool).sum())
    if "official_split" in full:
        rep["official_split_counts"] = {str(k): int(v) for k, v in full.official_split.value_counts().items()}
    v = find_violations(rep)
    if v:
        raise RuntimeError(f"QC report not aggregate-only: {v[:3]}")
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{ds}_qc.json").write_text(json.dumps(rep, indent=2))
    out = PROCESSED / ds
    out.mkdir(parents=True, exist_ok=True)
    full.to_parquet(out / "qc_per_file_LOCAL.parquet", index=False)
    return rep, full


def make_splits(full: pd.DataFrame, seed: int = 2026, fractions=(0.70, 0.15, 0.15)) -> pd.Series:
    """Group-aware stratified train/val/test. Duplicates (same pixel hash) are
    forced into the same group so they cannot leak across splits."""
    df = full[full.ok].copy()
    # merge groups that share a near-duplicate pixel hash
    parent = {g: g for g in df.group}

    def find(g):
        while parent[g] != g:
            parent[g] = parent[parent[g]]
            g = parent[g]
        return g
    for _, sub in df.groupby("ahash"):
        gs = list(sub.group.unique())
        for g in gs[1:]:
            parent[find(g)] = find(gs[0])
    df["split_group"] = df.group.map(find)
    split = pd.Series("train", index=df.index)
    if "official_split" in df:
        split[:] = df.official_split.values
        tr = df[df.official_split == "train"]
        rng = np.random.default_rng(seed)
        groups = tr.split_group.unique()
        val_groups = set(rng.choice(groups, size=max(1, int(len(groups) * 0.15)), replace=False))
        split[tr.index[tr.split_group.isin(val_groups)]] = "val"
        # official test images that duplicate a training image (same pixel hash) would leak; keep them out of test
        train_groups = set(tr.split_group)
        te = df[df.official_split == "test"]
        split[te.index[te.split_group.isin(train_groups)]] = "excluded"
        return split.reindex(full.index)
    y = df.label.astype(int).values
    g = df.split_group.values
    n_test = round(1 / fractions[2])
    sgkf = StratifiedGroupKFold(n_splits=n_test, shuffle=True, random_state=seed)
    trval_idx, test_idx = next(sgkf.split(df, y, g))
    split.iloc[test_idx] = "test"
    rest = df.iloc[trval_idx]
    n_val = round((fractions[0] + fractions[1]) / fractions[1])
    sgkf2 = StratifiedGroupKFold(n_splits=n_val, shuffle=True, random_state=seed + 1)
    tr_i, va_i = next(sgkf2.split(rest, rest.label.astype(int).values, rest.split_group.values))
    split.loc[rest.index[va_i]] = "val"
    return split.reindex(full.index)


def build_cache(ds: str, full: pd.DataFrame, split: pd.Series, size: int, mode: str,
                mask_mode: str | None = None) -> Path:
    keep = full.ok & split.notna()
    sub = full[keep]
    X = np.stack([resize_uint8(load_uint8(p, mode), size) for p in sub.path])
    arrays = {"X": X, "y": sub.label.fillna(-1).astype(int).values, "split": np.asarray(split[keep].astype(str).tolist(), dtype="U8"),
              "group_hash": np.asarray([hashlib.sha256(g.encode()).hexdigest()[:12] for g in sub.group], dtype="U12")}
    if mask_mode == "lungs":
        ms = []
        for _, r in sub.iterrows():
            m = (np.asarray(Image.open(r.mask_left).convert("L")) > 0) | (np.asarray(Image.open(r.mask_right).convert("L")) > 0)
            ms.append(resize_uint8((m * 255).astype(np.uint8), size, mask=True) > 127)
        arrays["M"] = np.stack(ms)
    elif mask_mode == "single":
        arrays["M"] = np.stack([resize_uint8(np.asarray(Image.open(p).convert("L")), size, mask=True) > 127
                                for p in sub["mask"]])
    out = PROCESSED / ds
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"cache_{size}_{mode}.npz"
    np.savez_compressed(path, **arrays)
    counts = pd.crosstab(split[keep], sub.label_name.fillna("(segmentation)"))
    meta = {"dataset_id": ds, "size": size, "mode": mode, "mask_mode": mask_mode, "images_count": int(len(sub)),
            "split_counts": {s: {str(k): int(v) for k, v in counts.loc[s].items()} for s in counts.index},
            "split_groups_count": {s: int(sub[split[keep] == s].group.nunique()) for s in ("train", "val", "test")},
            "split_rule": "group-aware stratified (StratifiedGroupKFold, seed 2026); near-duplicate pixel hashes share a group"
            if "official_split" not in sub else "official ISIC train/test; 15 % of training images held out as validation (seed 2026); official test images that duplicate a training image are excluded from test"}
    assert not find_violations(meta)
    (REPORTS / f"{ds}_splits.json").write_text(json.dumps(meta, indent=2))
    return path
