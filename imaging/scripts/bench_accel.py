"""Benchmark one training configuration on CPU and (if available) DirectML
(Intel Iris Xe through torch-directml), so the training scripts can choose the
faster device honestly. Writes the result to imaging/models/accel_benchmark.json.

    <venv>\\Scripts\\python.exe imaging\\scripts\\bench_accel.py cpu
    <venv-dml>\\Scripts\\python.exe imaging\\scripts\\bench_accel.py dml
"""
import json
import platform
import sys
import time
from pathlib import Path

import torch
import torchvision

OUT = Path(__file__).resolve().parents[1] / "models" / "accel_benchmark.json"


def run(device_name: str, steps: int = 6, batch: int = 16, size: int = 224) -> dict:
    if device_name == "dml":
        import torch_directml
        dev = torch_directml.device()
    else:
        dev = torch.device("cpu")
    m = torchvision.models.resnet18(num_classes=2).to(dev)
    opt = torch.optim.SGD(m.parameters(), lr=0.01)
    x = torch.randn(batch, 3, size, size).to(dev)
    y = torch.randint(0, 2, (batch,)).to(dev)
    lossf = torch.nn.CrossEntropyLoss()
    times = []
    for i in range(steps):
        t0 = time.perf_counter()
        opt.zero_grad()
        loss = lossf(m(x), y)
        loss.backward()
        opt.step()
        _ = float(loss.detach().to("cpu"))
        times.append(time.perf_counter() - t0)
    steady = times[2:]
    return {"device": device_name, "torch": torch.__version__, "threads": torch.get_num_threads(),
            "batch": batch, "image_size": size, "model": "resnet18 (random init)",
            "seconds_per_step": sum(steady) / len(steady), "images_per_second": batch * len(steady) / sum(steady),
            "python": platform.python_version()}


if __name__ == "__main__":
    r = run(sys.argv[1])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    data[r["device"]] = r
    OUT.write_text(json.dumps(data, indent=2))
    print(json.dumps(r))
