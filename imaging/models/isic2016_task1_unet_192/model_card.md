# Model card: isic2016_task1_unet_192

**Status:** pre-event PRACTICE BASELINE (K! Hacks 4.0 preparation). Not validated, not a medical device, not a diagnosis. Use only to rehearse the workflow; any event submission must be disclosed as pre-prepared (organiser clarification pending).

- **Task:** Dermoscopic skin-lesion segmentation (lesion boundary masks).
- **Data licence / terms:** ISIC 2016 Task 1: CC-0 (per the ISIC challenge data page)
- **Weights:** stored locally at `~\khacks-data\imaging_processed\models\isic2016_task1_unet_192`; CC-0 data: weights may be shared with attribution of ISIC.
- **Architecture:** U-Net, 4 levels, 16 base channels, from scratch
- **Input:** 192 px, colour; whole image resized (aspect ratio not kept)
- **Training:** Adam; seed 2026; device cpu; 61.3 min; torch 2.15.0+cpu
- **Split:** {"train": 766, "val": 134, "test": 376} (group-aware; test set never used for training or model selection)

## Held-out test results

- Dice mean 0.893 (median 0.929, 10th percentile 0.807)
- IoU mean 0.823; pooled Dice 0.903
- Pixel sensitivity 0.906; specificity 0.965

## Limitations

- One public dataset; no external validation; performance on other hospitals, devices or populations is unknown.
- Labels as provided by the dataset (no re-adjudication); class imbalance handled only by loss weighting.
- Small test sets give wide confidence intervals; numbers are for comparison between practice runs only.
- CAM/Grad-CAM heatmaps show where evidence for an output lies; they do not show that the output is correct.
- Images are resized without preserving aspect ratio; very different image sizes or modalities are out of scope.

_Generated 2026-12-10 17:17 by imaging/khimg/cards.py from metrics.json and config.json._
