# Model card: montgomery_unet_256

**Status:** pre-event PRACTICE BASELINE (K! Hacks 4.0 preparation). Not validated, not a medical device, not a diagnosis. Use only to rehearse the workflow; any event submission must be disclosed as pre-prepared (organiser clarification pending).

- **Task:** Chest X-ray lung-field segmentation (left + right lung masks drawn under radiologist supervision).
- **Data licence / terms:** NLM Montgomery set: public research data; do not share outside your research group; cite Jaeger et al. 2014 and Candemir et al. 2014
- **Weights:** stored locally at `~\khacks-data\imaging_processed\models\montgomery_unet_256`; keep within the team (dataset terms do not cover redistribution of derived weights).
- **Architecture:** U-Net, 4 levels, 16 base channels, from scratch
- **Input:** 256 px, greyscale; whole image resized (aspect ratio not kept)
- **Training:** Adam; seed 2026; device cpu; see run log (stopped run) min; torch 2.15.0+cpu
- **Split:** {"train": 98, "val": 20, "test": 20} (group-aware; test set never used for training or model selection)

## Held-out test results

- Dice mean 0.979 (median 0.982, 10th percentile 0.972)
- IoU mean 0.959; pooled Dice 0.979
- Pixel sensitivity 0.981; specificity 0.992

## Limitations

- One public dataset; no external validation; performance on other hospitals, devices or populations is unknown.
- Labels as provided by the dataset (no re-adjudication); class imbalance handled only by loss weighting.
- Small test sets give wide confidence intervals; numbers are for comparison between practice runs only.
- CAM/Grad-CAM heatmaps show where evidence for an output lies; they do not show that the output is correct.
- Images are resized without preserving aspect ratio; very different image sizes or modalities are out of scope.

_Generated 2026-12-10 14:47 by imaging/khimg/cards.py from metrics.json and config.json._
