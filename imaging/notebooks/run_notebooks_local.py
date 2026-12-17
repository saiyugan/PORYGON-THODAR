"""Execute the four notebooks locally (SMOKE configuration) and record the
honest execution status. Colab execution is NOT performed here.

    venv\\Scripts\\python.exe imaging\\notebooks\\run_notebooks_local.py
"""
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient

HERE = Path(__file__).resolve().parent
subprocess.run([sys.executable, str(HERE / "build_notebooks.py")], check=True)            # real notebooks
subprocess.run([sys.executable, str(HERE / "build_notebooks.py"), "--smoke"], check=True)  # SMOKE=True copies
smoke = HERE / "_smoke"
work = Path.home() / "khacks-data" / "notebook_runs"
work.mkdir(parents=True, exist_ok=True)
status = {"generated": time.strftime("%Y-%m-%d %H:%M"), "python": platform.python_version(),
          "colab": "NOT EXECUTED IN GOOGLE COLAB (no Colab access from this environment)",
          "local_configuration": "SMOKE = True (1 epoch, 64 px, subset for the audit) on the laptop CPU", "notebooks": {}}
for fn in sorted(p.name for p in smoke.glob("*.ipynb")):
    nb = nbformat.read(smoke / fn, as_version=4)
    t0 = time.time()
    client = NotebookClient(nb, timeout=3600, kernel_name="python3", resources={"metadata": {"path": str(work)}})
    try:
        client.execute()
        st = "EXECUTED LOCALLY WITHOUT ERRORS"
        err = None
    except Exception as exc:
        st = "FAILED LOCALLY"
        err = f"{type(exc).__name__}: {str(exc)[-1500:]}"
    out = work / ("executed_" + fn)
    nbformat.write(nb, out)
    status["notebooks"][fn] = {"status": st, "seconds": round(time.time() - t0), "error": err,
                               "executed_copy": str(out).replace(str(Path.home()), "~"),
                               "cells": len(nb.cells)}
    print(fn, st, round(time.time() - t0), "s", flush=True)
(HERE / "execution_status.json").write_text(json.dumps(status, indent=2))
sys.exit(0 if all(v["status"].startswith("EXECUTED") for v in status["notebooks"].values()) else 1)
