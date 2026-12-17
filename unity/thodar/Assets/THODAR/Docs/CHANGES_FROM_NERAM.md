# What was reused, disabled and added (NERAM v4 → THODAR)

Source: `E:\Unity\Projects\NERAM_v4_test\NERAM_Unity_Workspace_v4\unity_editor` (unchanged).
Copy: `E:\THODAR\` (Assets, Packages, ProjectSettings, config, integration, unity, tools, src; no Library, no _Recovery).

## Reused (unchanged code, used by THODAR)
- Generated room, lighting, reflection probe, post-processing, presentation look (`NeramSceneBuilder`, `NeramLook`)
- Patient mannequin, gown, anatomical hand/foot skin, arm supports (`Skin_hand_right` is the fit target for the rings)
- Camera rig with orbit/pan/zoom/free roam and room/keep-out limits (`CameraRig`, `NeramInputController`)
- Bedside monitor model (`OT_Patient_Monitor`): its screen now shows the THODAR dashboard
- IV stand and drip animation, doors, cabinets, wall O₂
- PanelSettings + runtime theme, the NERAM setup and validation pipeline (baseline)

## Disabled in the THODAR scene (still in the project, nothing deleted)
- Four thermal warming modules (hands, feet), their cables, connectors, cable hub, heater glow lights
- Thermal bedside controller (CH1–CH4) and the NERAM watch concept
- NERAM thermal dashboard app (`NERAM_App`: replay, thermal charts, forecast, view modes)
- Surgical lights, anaesthesia workstation, ventilator, instrument carts, suction, O₂ cylinders, scrub window, surgeon
- Operating-table column, base and pendant; NERAM demo monitor traces (`MonitorPulse`)
- Surgical drape → recoloured as a ward blanket; arm boards → padded arm rests

## Added (Assets/THODAR)
- Ward bed (mattress, frame, legs, castors, head/footboard, side rails with an arm gap), ward exam light
- Four-ring wearable, four wires, wrist strap, wrist processing unit with live display and internals view
- THODAR overlay, bedside monitor dashboard, wrist display, measurement-source abstraction, five scenarios,
  patient baseline + thresholds, event timeline, trends, validation, screenshot capture, 12 EditMode tests

## December 2026 additions

- New assemblies `Thodar.Ver` and `Thodar.Records` (pure C#), new runtime views (Patient app, Record & QR, Hourly
  reports, Vēr), story bar, wired/wireless concept toggle, bedside platform strip, 16-shot capture plan.
- Monitoring demo clock moved from 18 Dec 2026 to 9 Jan 2027 10:00 IST (date only; scenario rules unchanged).
- Working-copy manifest: removed unused `com.unity.ai.assistant`, `com.unity.ai.inference`,
  `com.unity.visualscripting`, `com.unity.collab-proxy` (backup: `Packages/manifest.from_neram_v4.json.bak`).
