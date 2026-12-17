# Four-ring wearable – Unity placeholder (for Neharikaa and Shreehan)

**Visual placeholder only.** Fitted to the NERAM mannequin's right hand so it looks correct on screen. These are
NOT design dimensions; replace them with your CAD/hardware values when available
(re-run `tools/thodar_wearable_fit.py`, or drop an FBX and we place it like the NERAM CAD).

| Part | Placeholder in Unity |
|---|---|
| Rings | 4 bands on index, middle, ring, little finger (thumb free). Inner cross-section fitted to each finger + 0.4 mm clearance; band 1.1 mm thick, 5 mm wide; superellipse section (n = 3), checked for zero skin intersection |
| Sensor pod | 5.8 × 2.2 × 4.2 mm on the palm side of each ring, with a status LED (green usable / amber low signal / dark off) |
| Wires | 4 flexible leads, Ø 1.1 mm, from each pod over the palm to the unit; 147–162 mm long on this hand; strain relief at the pod |
| Wrist unit | 32 × 11 × 40 mm (W × H × L) rounded enclosure on the volar wrist, 26 × 20 mm display, 4 wire ports on the distal face, status LED |
| Internals (see-through view) | illustrative blocks: processor module, wireless module, 4-channel sensor front end, battery. Not a BOM |
| Strap | 22 mm wide, 1.2 mm thick, around the measured wrist section |

Measured on the mannequin hand (hand frame, mm): finger widths at the ring position: index 18, middle 20,
ring 17, little 16; finger thickness 11–13. These describe the mannequin, not a real patient population.

Open questions for the team:
- Which optical channels/parameters each ring actually provides (Unity shows channels + signal quality only)
- Real wire gauge, connector type, ring sizes and wrist-unit dimensions (Neharikaa's CAD)
- What the wrist display really shows, and the update rate
