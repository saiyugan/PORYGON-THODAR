"""Smoke test of the imaging pipeline on SYNTHETIC images (no real data):
index -> QC -> split -> cache -> train 1 epoch -> metrics -> ONNX parity.
Run with the laptop venv (needs torch):  venv\\Scripts\\python.exe -m unittest imaging.tests.test_imaging_pipeline
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "imaging" / "scripts"


def make_fixture(raw: Path):
    rng = np.random.default_rng(0)
    base = raw / "montgomery"
    for sub in ("CXR_png", "ManualMask/leftMask", "ManualMask/rightMask"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    for i in range(40):
        lab = i % 2
        a = (rng.integers(0, 4096, (120, 100)) // (1 + lab)).astype(np.uint16)
        a[30:90, 20 + 40 * lab:40 + 40 * lab] = 4000
        name = f"MCUCXR_{i:04d}_{lab}.png"
        Image.fromarray(a).save(base / "CXR_png" / name)
        m = np.zeros((120, 100), np.uint8)
        m[30:90, 10:45] = 255
        Image.fromarray(m).save(base / "ManualMask" / "leftMask" / name)
        m2 = np.zeros((120, 100), np.uint8)
        m2[30:90, 55:90] = 255
        Image.fromarray(m2).save(base / "ManualMask" / "rightMask" / name)
    # one corrupt file must be detected
    (base / "CXR_png" / "MCUCXR_0999_0.png").write_bytes(b"not a png")


class ImagingSmoke(unittest.TestCase):
    def test_end_to_end(self):
        try:
            import torch  # noqa: F401
        except ImportError:
            self.skipTest("torch not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            env = dict(os.environ, KHACKS_IMAGING_RAW=str(tmp / "raw"), KHACKS_IMAGING_PROCESSED=str(tmp / "proc"),
                       KHACKS_IMAGING_REPORTS=str(tmp / "reports"), KHACKS_IMAGING_MODELS_DOC=str(tmp / "doc"))
            make_fixture(tmp / "raw")
            def run(*a):
                r = subprocess.run([sys.executable, *map(str, a)], env=env, capture_output=True, text=True)
                if r.returncode:
                    raise AssertionError(f"{a[0].name} failed:\n{r.stderr[-3000:]}")
                return r
            run(SCRIPTS / "prepare_dataset.py", "montgomery", "--size", "64", "--mode", "L", "--masks", "lungs")
            qc = json.loads((tmp / "reports" / "montgomery_qc.json").read_text())
            self.assertEqual(qc["corrupt_or_missing_count"], 0)  # corrupt file has no masks -> filtered by --masks
            sp = json.loads((tmp / "reports" / "montgomery_splits.json").read_text())
            self.assertEqual(sum(sum(v.values()) for v in sp["split_counts"].values()), 40)
            run(SCRIPTS / "train_segmentation.py", "montgomery", "--size", "64", "--mode", "L", "--epochs", "2")
            m = json.loads((tmp / "doc" / "montgomery_unet_64" / "metrics.json").read_text())
            self.assertIn("dice", m)
            self.assertLess(json.loads((tmp / "doc" / "montgomery_unet_64" / "onnx_check.json").read_text())
                            ["max_abs_diff_logits"], 1e-3)
            # classification on the same synthetic images (cxr cache via montgomery indexer)
            run(SCRIPTS / "prepare_dataset.py", "montgomery", "--size", "64", "--mode", "L")
            qc2 = json.loads((tmp / "reports" / "montgomery_qc.json").read_text())
            self.assertEqual(qc2["corrupt_or_missing_count"], 1)
            env["KHACKS_TEST_DATASET_ALIAS"] = "1"
            r = run(SCRIPTS / "train_classifier.py", "cxr_tb", "--size", "64", "--mode", "L", "--epochs", "1",
                    "--no-pretrained", "--cache-dataset", "montgomery")
            m = json.loads((tmp / "doc" / "cxr_tb_resnet18_64" / "metrics.json").read_text())
            self.assertEqual(m["n"], m["split_counts"]["test"])
            self.assertIn("ci95_bootstrap", m)
            chk = json.loads((tmp / "doc" / "cxr_tb_resnet18_64" / "onnx_check.json").read_text())
            self.assertLess(chk["max_abs_diff_logits"], 1e-3)
            self.assertTrue((tmp / "proc" / "models" / "cxr_tb_resnet18_64" / "model.onnx").exists())


if __name__ == "__main__":
    unittest.main()
