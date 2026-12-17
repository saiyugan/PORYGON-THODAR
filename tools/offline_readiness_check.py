"""Offline readiness check for event day (venue Wi-Fi may be absent or blocked).

Checks that everything the team needs runs from this laptop alone:
  1. Python packages import from the venv (no pip install needed on the day)
  2. Engine starts on loopback and streams schema 0.1 at ~10 Hz (temporary port; the
     locked engine/ files are only executed, never changed) + SHA-256 of the 7 files
  3. Replay adapter and ESP32 bridge start on loopback (temporary ports)
  4. Desktop renderer loads nothing from the internet (CSP + no remote URLs in code/assets)
  5. Local data is present: processed physiology outputs, workbook, imaging models
  6. Packaged app exists (hash recorded)
  7. Local Nemotron endpoint (optional; reported, not required)
Writes docs/offline_readiness_report.md and data/reports/offline_readiness.json.

    C:\\Users\\9a34s\\khacks-data\\venv\\Scripts\\python.exe tools\\offline_readiness_check.py
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
DATA = HOME / "khacks-data"
BUILD = HOME / "khacks-build" / "khacks-final" / "desktop" / "dist"
ENGINE_HASHES = {
    "config.py": "B423385A289A03624499AFEB74D786F6ACC9C24600446F83BC13BA0361B065B6",
    "README.md": "152D696738F1D5D5ACBE82C2F2C21D346B977412B33F5D2741147A063CB09F2E",
    "requirements.txt": "9EC828179A682425537349FB41440B48A47B1EF006B7B3E1D1542566D3EC6943",
    "server.py": "9F350D48481A2A37E81E57CA74E987142F26E37574461D03F60ECE463D480E38",
    "simulator.py": "4CEBD6DB272CD8A14E41F886BB2C4A4F7AB8EF6454EF9198B598AEB88EAC6375",
    "test_client.py": "D03DC8617AAB633A2BFEE86AEF0B8CFC78E96234A9D0BB1E82750015B8FBA190",
    "test_engine.py": "ECD7BAA4F9F8347677AC226035B9F5ED63FD02D6FB3E1F4547E94BED621C1D80",
}
results: list[dict] = []


def check(name, ok, detail="", required=True):
    results.append({"check": name, "ok": bool(ok), "required": required, "detail": str(detail)[:400]})
    print(("PASS " if ok else ("FAIL " if required else "WARN ")) + name + (f" — {detail}" if detail else ""), flush=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


async def count_frames(url, seconds=3.0, send=None):
    from websockets.asyncio.client import connect
    n, kinds = 0, set()
    async with connect(url, open_timeout=5) as ws:
        if send:
            await ws.send(json.dumps(send))
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds:
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=seconds))
            except asyncio.TimeoutError:
                break
            kinds.add(m.get("message_type"))
            n += m.get("message_type") == "telemetry"
    return n, kinds


def start(cmd, env, cwd=None, wait=2.5):
    p = subprocess.Popen(cmd, cwd=cwd, env={**os.environ, **env}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(wait)
    return p


def main():
    # 1 packages
    for mod in ["websockets", "numpy", "pandas", "pyarrow", "scipy", "sklearn", "openpyxl", "wfdb", "torch", "torchvision",
                "onnxruntime", "PIL", "matplotlib", "nbformat", "nbclient", "joblib"]:
        try:
            m = importlib.import_module(mod)
            check(f"import {mod}", True, getattr(m, "__version__", ""))
        except Exception as e:  # noqa: BLE001
            check(f"import {mod}", False, e)

    # 2 engine
    bad = [f for f, h in ENGINE_HASHES.items() if sha256(ROOT / "engine" / f) != h]
    check("Engine files unchanged (7 SHA-256)", not bad, "mismatch: " + ", ".join(bad) if bad else "7/7 match")
    port = free_port()
    p = start([sys.executable, "-B", "server.py"], {"ENGINE_PORT": str(port), "PYTHONDONTWRITEBYTECODE": "1"}, cwd=ROOT / "engine")
    try:
        n, _ = asyncio.run(count_frames(f"ws://127.0.0.1:{port}", 3.0))
        check("Engine streams on loopback", n >= 25, f"{n} telemetry frames in 3 s (~{n / 3:.1f} Hz)")
    except Exception as e:  # noqa: BLE001
        check("Engine streams on loopback", False, e)
    finally:
        p.terminate()

    # 3 replay + bridge
    port = free_port()
    p = start([sys.executable, "-B", str(ROOT / "replay" / "replay_server.py")], {"REPLAY_PORT": str(port)})
    try:
        _, kinds = asyncio.run(count_frames(f"ws://127.0.0.1:{port}", 2.0, send={"cmd": "list"}))
        check("Replay adapter starts on loopback", "replay_catalog" in kinds, sorted(k for k in kinds if k))
    except Exception as e:  # noqa: BLE001
        check("Replay adapter starts on loopback", False, e)
    finally:
        p.terminate()
    ip, sp = free_port(), free_port()
    p = start([sys.executable, "-B", str(ROOT / "hardware" / "esp32_bridge.py")],
              {"BRIDGE_ALLOW_NO_TOKEN": "1", "BRIDGE_INGEST_HOST": "127.0.0.1", "BRIDGE_INGEST_PORT": str(ip), "BRIDGE_STREAM_PORT": str(sp)})
    try:
        _, kinds = asyncio.run(count_frames(f"ws://127.0.0.1:{sp}", 1.5))
        check("ESP32 bridge starts (no device: status only, no telemetry)", kinds == {"bridge_status"}, sorted(k for k in kinds if k))
    except Exception as e:  # noqa: BLE001
        check("ESP32 bridge starts", False, e)
    finally:
        p.terminate()

    # 4 renderer has no remote dependencies
    rdir = ROOT / "desktop" / "renderer"
    html = (rdir / "index.html").read_text(encoding="utf-8")
    csp = re.search(r'Content-Security-Policy"\s+content="([^"]+)"', html)
    c = csp.group(1) if csp else ""
    conn = re.search(r"connect-src ([^;]+)", c)
    conn_ok = bool(conn) and all(t in ("'self'",) or re.match(r"wss?://(127\.0\.0\.1|localhost)(:\*|:\d+)?$", t) for t in conn.group(1).split())
    check("Renderer CSP: default-src none/self, connect-src loopback only",
          ("default-src 'none'" in c or "default-src 'self'" in c) and conn_ok, c[:200] or "no CSP meta")
    remote = []
    for f in list(rdir.rglob("*.html")) + list(rdir.rglob("*.css")) + [x for x in rdir.rglob("*.js") if "vendor" not in x.parts]:
        for m in re.finditer(r"""(?:src|href|url\(|import\s|fetch\()\s*=?\s*["']?(https?://[^"')\s]+)""", f.read_text(encoding="utf-8", errors="ignore")):
            if not re.match(r"https?://(127\.0\.0\.1|localhost)", m.group(1)):
                remote.append(f"{f.relative_to(ROOT)}: {m.group(1)}")
    check("No remote scripts/styles/fonts/fetches in the renderer", not remote, "; ".join(remote[:5]) or "none")
    # vendor files are generated by `npm run sync` in the build copy (they are build output, not source)
    built = HOME / "khacks-build" / "khacks-final" / "desktop" / "renderer"
    for need in ["vendor/ort/ort.wasm.min.js", "vendor/ort/ort-wasm-simd-threaded.wasm", "vendor/ort/ort-wasm-simd-threaded.mjs"]:
        where = [str(d) for d in (rdir, built) if (d / need).exists()]
        check(f"Bundled {need} (local WebAssembly runtime)", bool(where), "build copy" if where and "khacks-build" in where[-1] else "source tree")

    # 5 local data
    proc = DATA / "processed"
    check("Physiology workbook present", (proc / "K_Hacks_Physiological_Dataset_Features_and_QC.xlsx").exists())
    vj = proc / "K_Hacks_Physiological_Dataset_Features_and_QC_verification.json"
    check("Workbook verification ok", vj.exists() and json.loads(vj.read_text()).get("ok") is True)
    ts = sorted(x.stem for x in (proc / "timeseries").glob("*.parquet")) if (proc / "timeseries").exists() else []
    check("Processed time series for replay", bool(ts), ", ".join(ts))
    models = DATA / "imaging_processed" / "models"
    ready = sorted(d.name for d in models.iterdir() if (d / "model.onnx").exists()) if models.exists() else []
    check("Imaging models (ONNX) for the Imaging Lab", bool(ready), ", ".join(ready), required=False)
    sm = sorted(x.name for x in (proc / "models").glob("screening_*.joblib")) if (proc / "models").exists() else []
    check("Screening models (arrhythmia, apnea)", len(sm) >= 2, ", ".join(sm), required=False)

    # 6 packaged app
    exes = sorted(BUILD.glob("KHacks-Monitor-*0.4.0*.exe")) if BUILD.exists() else []
    check("Packaged desktop app v0.4.0", bool(exes), "; ".join(f"{e.name} {sha256(e)[:16]}…" for e in exes))

    # 7 Nemotron (optional)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2) as r:
            check("Local Nemotron (llama-server) /health", r.status == 200, "running", required=False)
    except Exception as e:  # noqa: BLE001
        check("Local Nemotron (llama-server) /health", False, f"not running now ({type(e).__name__}); start it with the C:\\AI launcher before the demo", required=False)

    req_fail = [r for r in results if r["required"] and not r["ok"]]
    out = {"generated": time.strftime("%Y-%m-%d %H:%M"), "python": sys.version.split()[0], "ready": not req_fail,
           "required_failures": len(req_fail), "results": results,
           "not_checkable_here": ["venue Wi-Fi behaviour (client isolation)", "ESP32 hardware itself", "Unity build (not in this repo)"]}
    (ROOT / "data" / "reports").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "reports" / "offline_readiness.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    L = ["# Offline readiness report", "", f"_Generated {out['generated']} by `tools/offline_readiness_check.py` on the team laptop._", "",
         f"**Result: {'READY' if out['ready'] else 'NOT READY'}** — {len(req_fail)} required check(s) failed.", "",
         "| Check | Result | Detail |", "|---|---|---|"]
    for r in results:
        L.append(f"| {r['check']} | {'PASS' if r['ok'] else ('FAIL' if r['required'] else 'WARN')} | {r['detail'].replace('|', '/')} |")
    L += ["", "Not checkable from software: " + "; ".join(out["not_checkable_here"]) + ".", "",
          "Re-run the morning of the event with Wi-Fi switched OFF to prove nothing needs the internet.", ""]
    (ROOT / "docs" / "offline_readiness_report.md").write_text("\n".join(L), encoding="utf-8")
    return 0 if out["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
