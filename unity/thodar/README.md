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
- tools/thodar_wearable_fit.py  produces the fit data
- Packages/manifest.json        package list used (unused AI, Visual Scripting and Collab packages removed)
- Packages/packages-lock.json   resolved package versions for that manifest

To use: copy Assets/THODAR into the NERAM v4 Unity project, use this Packages/manifest.json, open in Unity
6000.3.26f1, then run **THODAR > 1. Build THODAR ward scene**.

Status (17 Dec 2026, real Unity runs): project imported and compiled; EditMode tests 110 run, 109 passed,
1 skipped (a NERAM test marked Ignore), 0 failed, including all 23 THODAR tests; scene build validation
29 PASS / 0 FAIL with all four rings clear of the hand mesh. Play-mode screenshots not captured yet.

All patient data is synthetic. Wearable readings are SIMULATED. The QR shown in Unity is a placeholder that
encodes no data and is not scannable.

## Rural maternal-care simulation

- Assets/THODAR/Rural/Runtime   ThodarLiveClient (calls the real THODAR backend), RuralWorld (village, home,
                                PHC, characters built from primitives), RuralDemo (story, live panel, autorun)
- Assets/THODAR/Rural/Editor    RuralSceneBuilder: builds Assets/Scenes/THODAR_Rural.unity and the Windows player
- Assets/THODAR/Rural/Materials 20 materials

Build (Unity 6000.3.26f1, same project as above): menu **THODAR > 4. Build rural maternal-care scene**, or

    Unity.exe -batchmode -quit -projectPath <project> -executeMethod Thodar.Rural.EditorTools.RuralSceneBuilder.BuildSceneAndPlayerBatch -logFile <log>

The player needs the THODAR demo backend on 127.0.0.1:8772 (tools/demo/Start_THODAR_Demo.cmd); without it the
panel says NOT CONNECTED and the story is narration only. `-thodar-autorun` plays the whole journey and saves
screenshots. Its "Open the THODAR Field app" button runs E:\THODAR_demo\Start_THODAR_Demo.cmd
(`-thodar-demo-dir` changes the folder).

Status (18 Dec 2026, real runs): scene and player built (6 URP shader variants failed to compile for lack of
memory; nothing in the scene renders missing); autorun against a copy of the demo database completed every
step through the real API. Editor Play mode was not exercised by hand.
