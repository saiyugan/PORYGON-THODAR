"""Index -> QC -> group-aware split -> resized cache for one imaging dataset.

    venv\\Scripts\\python.exe imaging\\scripts\\prepare_dataset.py cxr_tb --size 224 --mode L
    venv\\Scripts\\python.exe imaging\\scripts\\prepare_dataset.py montgomery --size 256 --mode L --masks lungs
    venv\\Scripts\\python.exe imaging\\scripts\\prepare_dataset.py isic2016_task1 --size 192 --mode RGB --masks single
    venv\\Scripts\\python.exe imaging\\scripts\\prepare_dataset.py pad_ufes_20 --size 224 --mode RGB
    venv\\Scripts\\python.exe imaging\\scripts\\prepare_dataset.py sipakmed --size 128 --mode RGB
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from khimg.datasets import INDEXERS  # noqa: E402
from khimg.qc import build_cache, make_splits, run_qc  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("dataset")
ap.add_argument("--size", type=int, required=True)
ap.add_argument("--mode", default="RGB")
ap.add_argument("--masks", default=None, choices=[None, "lungs", "single"])
a = ap.parse_args()
idx = INDEXERS[a.dataset]()
if a.masks == "lungs":
    idx = idx[idx.mask_left.notna() & idx.mask_right.notna()].reset_index(drop=True)
rep, full = run_qc(a.dataset, idx, a.mode)
print(json.dumps({k: rep[k] for k in ("images_indexed", "images_decoded_ok", "corrupt_or_missing_count",
                                       "exact_duplicate_files_count", "near_duplicate_pixel_hash_count")}))
split = make_splits(full)
path = build_cache(a.dataset, full, split, a.size, a.mode, a.masks)
print("cache:", path)
