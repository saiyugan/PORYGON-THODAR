"""Dataset indexers: one row per image with label, grouping key and masks.

The grouping key is what must never be split across train/val/test:
* NLM CXR sets: one image per person (NLM readme: one X-ray per case), so the
  image stem is the group.
* PAD-UFES-20: ``patient_id`` from metadata.csv (several images per patient).
* SIPaKMeD: the source cluster image (cells cropped from the same slide image
  stay together), i.e. ``<class>/<cluster number>``.
* ISIC 2016 Task 1: no patient/lesion id is provided; the official
  training/test split is used as is (stated as a limitation).
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from . import RAW

CXR_CLASSES = ["normal", "tuberculosis"]
PAD_CLASSES = ["ACK", "BCC", "MEL", "NEV", "SCC", "SEK"]
SIPAKMED_CLASSES = ["Dyskeratotic", "Koilocytotic", "Metaplastic", "Parabasal", "Superficial-Intermediate"]


def _nlm(name: str, prefix: str) -> pd.DataFrame:
    rows = []
    base = RAW / name
    for p in sorted((base / "CXR_png").glob(f"{prefix}_*.png")):
        m = re.match(rf"{prefix}_(\d+)_([01])$", p.stem)
        if not m:
            continue
        left = base / "ManualMask" / "leftMask" / p.name
        right = base / "ManualMask" / "rightMask" / p.name
        rows.append({"dataset": name, "path": str(p), "label": int(m.group(2)),
                     "label_name": CXR_CLASSES[int(m.group(2))], "group": f"{name}/{m.group(1)}",
                     "mask_left": str(left) if left.exists() else None,
                     "mask_right": str(right) if right.exists() else None})
    return pd.DataFrame(rows)


def index_montgomery() -> pd.DataFrame:
    return _nlm("montgomery", "MCUCXR")


def index_shenzhen() -> pd.DataFrame:
    return _nlm("shenzhen", "CHNCXR")


def index_cxr_tb() -> pd.DataFrame:
    return pd.concat([index_montgomery(), index_shenzhen()], ignore_index=True)


def index_isic2016_task1() -> pd.DataFrame:
    base = RAW / "isic2016_task1" / "extracted"
    masks = {p.stem.replace("_Segmentation", ""): p for p in base.rglob("ISIC_*_Segmentation.png")}
    rows = []
    for p in sorted(base.rglob("ISIC_*.jpg")):
        split = "test" if "Test" in str(p.parent) else "train"
        mk = masks.get(p.stem)
        rows.append({"dataset": "isic2016_task1", "path": str(p), "label": None, "label_name": None,
                     "group": f"isic/{p.stem}", "official_split": split, "mask": str(mk) if mk else None})
    return pd.DataFrame(rows)


def index_pad_ufes_20() -> pd.DataFrame:
    base = RAW / "pad_ufes_20"
    meta = pd.read_csv(base / "_downloads" / "metadata.csv")
    files = {p.name: p for p in (base / "extracted").rglob("*.png")}
    rows = []
    for _, r in meta.iterrows():
        p = files.get(r["img_id"])
        rows.append({"dataset": "pad_ufes_20", "path": str(p) if p else None, "label": PAD_CLASSES.index(r["diagnostic"]),
                     "label_name": r["diagnostic"], "group": f"pad/{r['patient_id']}",
                     "lesion": f"pad/{r['lesion_id']}", "biopsed": bool(r.get("biopsed", False))})
    return pd.DataFrame(rows)


def index_sipakmed() -> pd.DataFrame:
    base = RAW / "sipakmed" / "extracted"
    rows = []
    for cls in SIPAKMED_CLASSES:
        for p in sorted(base.rglob("*.bmp")):
            parts = [q.lower() for q in p.parts]
            if f"im_{cls}".lower() not in parts or "cropped" not in parts:
                continue
            m = re.match(r"(\d+)_\d+$", p.stem)
            if not m:
                continue
            rows.append({"dataset": "sipakmed", "path": str(p), "label": SIPAKMED_CLASSES.index(cls),
                         "label_name": cls, "group": f"sipakmed/{cls}/{m.group(1)}"})
    return pd.DataFrame(rows)


INDEXERS = {
    "montgomery": index_montgomery,
    "shenzhen": index_shenzhen,
    "cxr_tb": index_cxr_tb,
    "isic2016_task1": index_isic2016_task1,
    "pad_ufes_20": index_pad_ufes_20,
    "sipakmed": index_sipakmed,
}
