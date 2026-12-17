# THODAR Wearable v2 — Component Inventory and Provisional Dimensions

**Fusion file:** Default Project › THODAR Wearable v2 › *THODAR Wearable v2 - Working Copy* (saved 17 Dec 2026, exploded view OFF)
**Untouched original:** *THODAR Wearable - Baseline (pre-v2)* in the same folder
**Scripts, logs and images:** `Documents\THODAR_Wearable_v2\`
**Interference check:** 0 interferences across 126 visible solid bodies

---

## 1. Assembly structure

```
THODAR Wearable v2 - Working Copy
├── Central Wearable Assembly                  (Group 3)
├── Ring Sensor Assembly 01 … 04               (Group 1)
├── Flexible Cables  +  Wearable-side Connector (existing, kept in place for Storyboards 1–3)
└── Cable Assembly                              (Group 2)
    ├── Ring-side Connectors
    └── Cable Retention Clip
```

## 2. Ring Sensor Assembly (×4: R01–R04)

| # | Component | Role | New in v2? |
|---|-----------|------|-----------|
| 1 | Outer Ring Housing - R0n | Structural band; photodiode pocket (12–40°) and cable channel cut | modified |
| 2 | Inner Optical Window - R0n | Skin-contact transparent window | existing |
| 3 | Window Retaining Lip A - R0n | Holds the window, front edge | new |
| 4 | Window Retaining Lip B - R0n | Holds the window, rear edge | new |
| 5 | Red LED 660 nm - R0n | SpO₂ red emitter | existing (renamed) |
| 6 | Infrared LED 880-940 nm - R0n | SpO₂ IR emitter | existing (renamed) |
| 7 | Photodiode - R0n | Optical detector (silicon, active area shown) | new |
| 8 | Optical Isolation Barrier - R0n | Blocks direct LED→PD light leakage | new |
| 9 | Sensor Retaining Frame - R0n | Locates emitters/detector on the flex | new |
| 10 | Sensor PCB (Flex) - R0n | Polyimide flex carrying LEDs, PD and the cable tail | extended |
| 11 | Sensor Module Housing - R0n | Top pod; hollowed, cable hole and channel | modified |
| 12 | Module PCB - R0n | Rigid board inside the pod | new |
| 13 | Optical AFE MAX86141 - R0n | LED driver / PD front end | new |
| 14 | Module Receptacle - R0n | Cable connector on module PCB | new |
| 15 | Cable Strain Relief - R0n | Boot at the cable exit (bored through) | new component, existing body |

## 3. Central Wearable Assembly

| # | Component | Notes |
|---|-----------|-------|
| 1 | Enclosure Base (with Strap) | Cavity cut (2.5 wall), USB-C, button and light-pipe openings |
| 2 | Top Cover | Split at z 38.3, removable, display recess |
| 3 | PCB Mounting Supports | 4 standoffs |
| 4 | Battery Compartment | Tray with walls |
| 5 | Battery | Li-Po cell with leads |
| 6 | Main PCB sub-assembly: | |
|   | – Main PCB Board | |
|   | – Microcontroller nRF52840 | BLE SoC |
|   | – Optical AFE Interface | Bus / interface to the ring AFEs |
|   | – Voltage Regulator | |
|   | – Charging Circuit | |
|   | – Battery Protection Circuit | |
|   | – BLE Antenna | Kept away from the battery edge |
|   | – Battery Connector | |
|   | – USB-C Connector | |
|   | – Power Button Switch | |
|   | – Status LED | |
|   | – Ring Cable Receptacle | Mates with the wearable-side connector |
| 7 | Power Button | External cap |
| 8 | Status LED Light Pipe | |
| 9 | Display Panel | Optional module |
| 10 | Display Cover Glass | existing (renamed) |
| 11 | Display UI Graphics | existing, cosmetic (excluded from interference check) |

## 4. Interconnection / Cable Assembly

| Component | Notes |
|-----------|-------|
| Flexible Cables (×4) | Existing; cut-clear through the sleeves for cables 1 and 4 |
| Wearable-side Connector | Existing; strain relief bored for the cables |
| Ring-side Connectors (×4) | Plug into the module receptacles |
| Cable Retention Clip | Bundles the four cables at the wearable end |

## 5. Views delivered (`Views\` folder; also stored as Named Views in the file)

01 Assembled – Complete Product · 02 Ring Sensor – Close-up · 03 Inner Optical Sensor Arrangement · 04 Central Wearable Enclosure · 05 Internal PCB Arrangement · 06 Cable Interconnection Arrangement · 07 Exploded – Complete Assembly · 08 Exploded – Ring Sensor Assembly · 09 Exploded – Wearable Electronics · 10 Section – Optical Sensor Cavity (use the **from +Y** image; the −Y image looks at the uncut face).

Images are 2400×1500 viewport captures, not photoreal renders.

## 6. Provisional dimensions (model units, mm)

- **Overall scale:** the model is about 2× life size. Ring parts come from ring_concept at a scale of 2.43. Wearable electronics are placeholders scaled 1.5× (user parameter `v2_k_wearable`).
- **Ring (local, before scale):**
  - Inner radius 17
  - Outer radius 20.64
  - Cavity floor 19.19
  - Photodiode sector 12–40°
- **Wearable enclosure:**
  - Stadium outline: separation 20, R 33.47
  - Wall 2.5 (`v2_enc_wall`)
  - Floor z 31.5
  - Cover split z 38.3 (`v2_cover_split_z`)
  - Top z 40.1
- **Main PCB:** z 34.0–35.2, thickness 1.2 (`v2_pcb_t`). Standoff height is set by `v2_standoff_h`.
- **Component footprints:** the nRF52840, AFE, regulator, charger, protection, connectors and battery are representative blocks, not vendor STEP models.

## 7. Open decisions to confirm

1. **Real scale.** Bring the model to 1:1, for example a ring inner diameter of 17–20 mm by finger size and a wearable of about 45 × 38 mm.
2. **Cable conductors.** Provisionally 8 per ring: VLED, VDD, GND, SCLK, SDI, SDO, CS, INT. A per-ring AFE suggests SPI with a shared bus plus individual CS lines.
3. **AFE location.** One MAX86141 in each ring module (as modelled) or a single AFE in the wearable with analogue lines to each ring.
4. **Battery capacity and size.** These set the enclosure height.
5. **Display.** Keep or remove the optional display.
6. **Connector part numbers** for both the ring side and the wearable side.
7. **Vendor STEP models.** Replace the placeholder blocks with them.
8. **Window material and thickness**, which sets the lip geometry.

## 8. How to use the exploded view

- **Option 1:** Utilities › Scripts and Add-Ins › **+** › pick `THODAR_Exploded_View` › Run.
- **Option 2:** in Text Commands (Py), run:
  `import runpy; runpy.run_path(r'C:\Users\User\Documents\THODAR_Wearable_v2\THODAR_Exploded_View\THODAR_Exploded_View.py')['run'](None)`

Run it once to turn the exploded view **on** (three labelled groups) and again to turn it **off** (everything returns to its assembled position). Turn it OFF before saving. Storyboards 1–3 in the Animation workspace are unchanged.

## 9. File safety record

- Nothing was deleted.
- The baseline was not overwritten.
- ring_concept was not modified.
- Existing bodies were cut or moved into new components rather than removed.
- One spare construction plane from a failed first section attempt was reused, not deleted.
