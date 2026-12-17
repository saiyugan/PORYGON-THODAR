# THODAR — Wired Multi-Ring Optical Wearable: CAD (v2)

Mechanical CAD for the THODAR wearable: a central wrist unit connected by flexible cables to four optical ring sensors (red 660 nm + IR 880–940 nm LEDs and a photodiode, in the style of a pulse oximeter).

**CAD lead:** Neharikaa M · **Tool:** Autodesk Fusion · **Version:** v2 (17 Dec 2026)

## Folder layout

```
CAD/
  THODAR_Wearable_v2.f3d    Fusion archive, fully editable (components, named views, storyboards)
  THODAR_Wearable_v2.step   Neutral 3D model for SolidWorks, FreeCAD, KiCad 3D and similar tools
renders/                    10 standard views (PNG, 2400×1500 viewport captures)
docs/
  Component_Inventory.md    Every component, provisional dimensions and open design decisions
scripts/
  THODAR_Exploded_View/     Fusion script that turns the labelled exploded view on and off
  build/                    Fusion API scripts used to build v2 (for reference and reproducibility)
```

## Opening the model

- **Fusion:** File › Open › *Open from my computer* › `CAD/THODAR_Wearable_v2.f3d`
- **Any other CAD tool:** import `CAD/THODAR_Wearable_v2.step`

## Assemblies

1. **Ring Sensor Assembly 01–04.** Housing, inner optical window and retaining lips, red/IR LEDs, photodiode, optical isolation barrier, flex PCB, module PCB with MAX86141 AFE, receptacle and strain relief.
2. **Cable and Interconnection Assembly.** Four flexible cables, ring-side and wearable-side connectors, retention clip.
3. **Central Wearable Assembly.** Enclosure base with strap, removable top cover, PCB supports, battery and compartment, and the main PCB carrying the nRF52840, AFE interface, regulator, charger, protection, BLE antenna, USB-C, button, status LED and ring receptacle. Optional display.

The interference check finds 0 overlaps across 126 bodies.

## Exploded view (Fusion)

1. Utilities › Scripts and Add-Ins › **+** › select the `scripts/THODAR_Exploded_View` folder › Run.
2. In the Browser, double-click Named View **07 Exploded - Complete Assembly**.
3. Run the script again to reassemble. **Turn it off before saving.**

## Status and limitations

- The model is about **2× life size**. It still needs scaling to 1:1 once the ring finger size and wearable footprint are fixed.
- Electronic parts are **placeholder blocks**, not vendor STEP models.
- The cable pin-out (VLED, VDD, GND, SCLK, SDI, SDO, CS, INT) is provisional.

See `docs/Component_Inventory.md` for the full list of open decisions.
