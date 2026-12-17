# Offline readiness report

_Generated 2026-12-10 17:21 by `tools/offline_readiness_check.py` on the team laptop._

**Result: READY** — 0 required check(s) failed.

| Check | Result | Detail |
|---|---|---|
| import websockets | PASS | 15.0.1 |
| import numpy | PASS | 2.5.4 |
| import pandas | PASS | 3.1.2 |
| import pyarrow | PASS | 26.0.1 |
| import scipy | PASS | 1.18.1 |
| import sklearn | PASS | 1.10.0 |
| import openpyxl | PASS | 3.1.5 |
| import wfdb | PASS | 6.2.0 |
| import torch | PASS | 2.15.0+cpu |
| import torchvision | PASS | 0.29.2+cpu |
| import onnxruntime | PASS | 1.32.0 |
| import PIL | PASS | 13.0.0 |
| import matplotlib | PASS | 3.11.2 |
| import nbformat | PASS | 5.11.1 |
| import nbclient | PASS | 0.11.0 |
| import joblib | PASS | 1.6.0 |
| Engine files unchanged (7 SHA-256) | PASS | 7/7 match |
| Engine streams on loopback | PASS | 30 telemetry frames in 3 s (~10.0 Hz) |
| Replay adapter starts on loopback | PASS | ['replay_catalog', 'replay_status'] |
| ESP32 bridge starts (no device: status only, no telemetry) | PASS | ['bridge_status'] |
| Renderer CSP: default-src none/self, connect-src loopback only | PASS | default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; base-uri 'none'; form-action 'n |
| No remote scripts/styles/fonts/fetches in the renderer | PASS | none |
| Bundled vendor/ort/ort.wasm.min.js (local WebAssembly runtime) | PASS | build copy |
| Bundled vendor/ort/ort-wasm-simd-threaded.wasm (local WebAssembly runtime) | PASS | build copy |
| Bundled vendor/ort/ort-wasm-simd-threaded.mjs (local WebAssembly runtime) | PASS | build copy |
| Physiology workbook present | PASS |  |
| Workbook verification ok | PASS |  |
| Processed time series for replay | PASS | bidmc_full, eicu_crd_demo, mimic_iv_demo, vitaldb_subset |
| Imaging models (ONNX) for the Imaging Lab | PASS | cxr_tb_resnet18_224, isic2016_task1_unet_192, montgomery_unet_256, pad_ufes_20_resnet18_224 |
| Screening models (arrhythmia, apnea) | PASS | screening_apnea_hgb.joblib, screening_arrhythmia_hgb.joblib |
| Packaged desktop app v0.4.0 | PASS | KHacks-Monitor-0.4.0-portable.exe 3514AA987CD43557…; KHacks-Monitor-Setup-0.4.0.exe 0BDDC1AB1D967497… |
| Local Nemotron (llama-server) /health | WARN | not running now (URLError); start it with the C:\AI launcher before the demo |

Not checkable from software: venue Wi-Fi behaviour (client isolation); ESP32 hardware itself; Unity build (not in this repo).

Re-run the morning of the event with Wi-Fi switched OFF to prove nothing needs the internet.
