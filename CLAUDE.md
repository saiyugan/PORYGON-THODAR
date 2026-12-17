# CLAUDE.md

<!-- handoff:learnings:begin -->
## Session Learnings (auto-updated by handoff)

### Implicit Rules
- Never modify engine/; no force push; stage files explicitly
- C: ~200 MB free: put TEMP, npm/electron/UPM caches, builds on E:
- Python venv C:\Users\9a34s\khacks-data\venv\Scripts\python.exe with -B
- Demo accounts in E:\THODAR_demo\demo_credentials.txt (never print/commit)

### Key Decisions
- Decision: field app = Electron field-mode window (--thodar-field --thodar-url --demo-dir) of existing desktop app — Reason: reuse security model, same backend
- Decision: isolated demo DB E:\THODAR_demo\thodar_demo.db on port 8772 with pristine copy + Reset script — Reason: never touch dev DB or Ver demo cases
- Decision: ASHA = community_health_worker role; data source health_worker_recorded unverified; cannot create conditions/prescriptions/clinical notes — Reason: clinical safety
- Decision: Unity RuralDemo calls real backend via UnityWebRequest with demo creds; shows LIVE vs narration-only — Reason: no fake app claims
- Decision: CRLF files already stored CRLF (qr.py, main.js, thodar.js, preload.js) left as-is — Reason: avoid churn; added lines verified CR-only

<!-- handoff:learnings:end -->
