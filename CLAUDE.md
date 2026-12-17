# CLAUDE.md

<!-- handoff:learnings:begin -->
## Session Learnings (auto-updated by handoff)

### Implicit Rules
- Never modify engine/ (7 SHA-256 checked); never push; no remotes; commit locally only
- Python: C:\Users\9a34s\khacks-data\venv\Scripts\python.exe; run with -B and PYTHONDONTWRITEBYTECODE=1
- Backend start: cd backend; THODAR_ENV=development; python -m uvicorn thodar.main:app --host 127.0.0.1 --port 8770; tests: python -B -m unittest discover -s tests -t .
- Desktop unit tests: node --test tests/unit/*.test.mjs (no node_modules needed); e2e: node tests/integration/records_browser.mjs (port 8771, DB copy)
- C: drive nearly full (~1.7 GB): no Electron rebuild/downloads until Sai frees space
- Never read dashboard/.env.local or .vercel/; never print dev passwords
- Team: Sai software, Shreehan hardware (ESP32 node), Neharikaa CAD; Unity separate on Ventoy pendrive

### Key Decisions
- Decision: backend in separate backend/ on 127.0.0.1:8770 — Reason: engine locked; 8000 reserved for local dashboard server in Nemotron CORS list
- Decision: packages pinned in shared venv (fastapi 0.168.1, uvicorn 0.58.0 plain, SQLAlchemy 2.1.10, httpx 0.29.0 test-only) — Reason: approved only in existing venv; dry-run showed additions only, websockets 15.0.1 untouched
- Decision: access only via access_grants (registration auto-grant or patient consent); hospital_admin no record access; 404 for inaccessible records with denial audited — Reason: no default access, no id enumeration
- Decision: provenance/source/verification set server-side; patient/caregiver data always *_reported + unverified; clinical_notes clinician-only — Reason: never trust client, prescription != intake
- Decision: scrypt password hashes, opaque tokens stored as SHA-256, dev seed only with THODAR_ENV=development, prod refuses dev accounts — Reason: no plaintext secrets, seed can't become prod default
- Decision: desktop token held only in main-process memory (desktop/main/thodar.js), fixed 11-op whitelist, renderer CSP unchanged — Reason: renderer has no http permission; keep Electron hardening
- Decision: monitoring adapter + personal baselines design-only (docs/thodar_phase2_integration_design.md); patient association must be explicit monitoring session — Reason: avoid readings under wrong patient; new endpoints need user approval

<!-- handoff:learnings:end -->
