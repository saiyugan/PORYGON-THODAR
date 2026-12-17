# THODAR Unity digital twin (source only)

THODAR-authored Unity source for the bedside / wearable digital twin. It is an add-on to the team's earlier
NERAM Unity 6 project (Unity 6000.3.26f1, URP 17.3); the NERAM project itself, Unity Library/, generated
meshes, materials and scenes are **not** in this repository (size, and they are rebuilt by the builder).

Contents
- Assets/THODAR/Scripts/Core    monitoring engine, scenarios, thresholds (pure C#)
- Assets/THODAR/Scripts/Ver     Ver medication-roots model and four deterministic detectors (pure C#, demo copy)
- Assets/THODAR/Scripts/Records hourly report generator and complete-record model (pure C#)
- Assets/THODAR/Scripts/Runtime app, overlay, bedside monitor, wrist display, patient app / QR / reports / Ver panels
- Assets/THODAR/Editor          scene builder (NERAM theatre -> ward), validation, screenshot capture
- Assets/THODAR/Tests/EditMode  23 EditMode tests
- Assets/THODAR/Data            ring/wire/wrist-unit fit to the mannequin hand
- Assets/THODAR/Docs            README, integration contract (proposed shapes, no endpoints), wearable spec, changes
- 	ools/thodar_wearable_fit.py  produces the fit data
- Packages/manifest.json        package list used (unused AI, Visual Scripting and Collab packages removed)

To use: copy Assets/THODAR into the NERAM v4 Unity project, use this Packages/manifest.json, open in Unity
6000.3.26f1, then run **THODAR > 1. Build THODAR ward scene**.

Status (17 Dec 2026, real Unity runs): project imported and compiled; EditMode tests 110 run, 109 passed,
1 skipped (a NERAM test marked Ignore), 0 failed, including all 23 THODAR tests; scene build validation
29 PASS / 0 FAIL with all four rings clear of the hand mesh. Play-mode screenshots not captured yet.

All patient data is synthetic. Wearable readings are SIMULATED. The QR shown in Unity is a placeholder that
encodes no data and is not scannable.