# AGENTS.md

<!-- handoff:learnings:begin -->
## Session Learnings (auto-updated by handoff)

### Implicit Rules
- Never modify engine/ (7 SHA-256 checked); schema 0.1 port 8765
- Patient data stays in C:\Users\9a34s\khacks-data; never upload; NLM sets never to Colab
- Never read/copy dashboard/.env.local or .vercel/
- Do not delete anything; stop only own PIDs; keep C:\VivadoSetup and C:\AI launcher
- venv: C:\Users\9a34s\khacks-data\venv\Scripts\python.exe; build copy %USERPROFILE%\khacks-build\khacks-final
- Laptop clock ~5.5h behind IST
- Transfer container->laptop via /mnt/user-data/outputs + device_commit_files (repo and khacks-data connected)

### Key Decisions
- Decision: train on CPU not DirectML — Reason: only 1.2x faster and needs old torch 2.4.1
- Decision: new data paths as separate adapters (replay 8766, ESP32 bridge 8767/8768) — Reason: engine/ locked, schema 0.1 unchanged
- Decision: Imaging Lab loads models by name via main-process IPC, ORT web WASM single thread — Reason: renderer sandbox, no paths from renderer
- Decision: ISIC official test images duplicating train images set to split 'excluded' in khimg/qc.py — Reason: 3 byte-identical leaks found
- Decision: montgomery seg finalized from best checkpoint (epoch 38) via --finalize-only — Reason: user paused training; no extra training
- Decision: patient images/CAM outputs never staged to cloud; executed notebooks stay in ~/khacks-data/notebook_runs — Reason: privacy rule

<!-- handoff:learnings:end -->
