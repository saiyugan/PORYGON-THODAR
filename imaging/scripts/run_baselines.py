"""Run the full practice-baseline pipeline for every imaging dataset whose raw
files are present: prepare (index -> QC -> split -> cache) then train/evaluate.
Each step's output goes to ~/khacks-data/logs/baselines_<job>.log; a summary
of what ran, what was skipped and why goes to imaging/models/run_summary.json.

    venv\\Scripts\\python.exe imaging\\scripts\\run_baselines.py [job ...]
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from khimg import MODELS_DOC, RAW  # noqa: E402

LOGS = Path.home() / "khacks-data" / "logs"
JOBS = {
    "montgomery_seg": {"needs": ["montgomery"], "steps": [
        ["prepare_dataset.py", "montgomery", "--size", "256", "--mode", "L", "--masks", "lungs"],
        ["train_segmentation.py", "montgomery", "--size", "256", "--mode", "L", "--epochs", "60", "--patience", "10", "--max-minutes", "40"]]},
    "isic_seg": {"needs": ["isic2016_task1"], "steps": [
        ["prepare_dataset.py", "isic2016_task1", "--size", "192", "--mode", "RGB", "--masks", "single"],
        ["train_segmentation.py", "isic2016_task1", "--size", "192", "--mode", "RGB", "--epochs", "40", "--patience", "8", "--max-minutes", "60"]]},
    "cxr_tb_cls": {"needs": ["montgomery", "shenzhen"], "steps": [
        ["prepare_dataset.py", "cxr_tb", "--size", "224", "--mode", "L"],
        ["train_classifier.py", "cxr_tb", "--size", "224", "--mode", "L", "--epochs", "15", "--batch", "24", "--max-minutes", "60"]]},
    "pad_cls": {"needs": ["pad_ufes_20"], "steps": [
        ["prepare_dataset.py", "pad_ufes_20", "--size", "224", "--mode", "RGB"],
        ["train_classifier.py", "pad_ufes_20", "--size", "224", "--mode", "RGB", "--epochs", "15", "--batch", "32", "--max-minutes", "75"]]},
    "sipakmed_cls": {"needs": ["sipakmed"], "steps": [
        ["prepare_dataset.py", "sipakmed", "--size", "128", "--mode", "RGB"],
        ["train_classifier.py", "sipakmed", "--size", "128", "--mode", "RGB", "--epochs", "15", "--batch", "48", "--max-minutes", "60"]]},
}


def ready(name: str) -> bool:
    base = RAW / name
    if name in ("montgomery", "shenzhen"):
        return (base / "CXR_png").exists() and Path(f"{Path(__file__).resolve().parents[1]}/data/manifests/{name}.json").exists()
    return (base / "extracted").exists()


def main(selected):
    LOGS.mkdir(parents=True, exist_ok=True)
    summary_path = MODELS_DOC / "run_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    for job, spec in JOBS.items():
        if selected and job not in selected:
            continue
        missing = [n for n in spec["needs"] if not ready(n)]
        if missing:
            summary[job] = {"status": "SKIPPED", "reason": f"raw data not ready: {missing}", "at": time.strftime("%Y-%m-%d %H:%M")}
            print(job, "skipped", missing, flush=True)
            continue
        t0 = time.time()
        status = "COMPLETED"
        with (LOGS / f"baselines_{job}.log").open("a", encoding="utf-8") as log:
            for step in spec["steps"]:
                log.write(f"\n=== {' '.join(step)}\n")
                log.flush()
                r = subprocess.run([sys.executable, "-B", str(HERE / step[0]), *step[1:]], stdout=log, stderr=subprocess.STDOUT)
                if r.returncode:
                    status = f"FAILED at {step[0]} (exit {r.returncode})"
                    break
        summary[job] = {"status": status, "minutes": round((time.time() - t0) / 60, 1), "at": time.strftime("%Y-%m-%d %H:%M"),
                        "log": f"~/khacks-data/logs/baselines_{job}.log"}
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(json.dumps(summary, indent=2))
        print(job, status, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
