# Model card: pad_ufes_20_resnet18_224

**Status:** pre-event PRACTICE BASELINE (K! Hacks 4.0 preparation). Not validated, not a medical device, not a diagnosis. Use only to rehearse the workflow; any event submission must be disclosed as pre-prepared (organiser clarification pending).

- **Task:** Smartphone skin-lesion images: 6 diagnostic classes (ACK, BCC, MEL, NEV, SCC, SEK).
- **Data licence / terms:** PAD-UFES-20: CC BY 4.0 (Mendeley Data); cite Pacheco et al. 2020
- **Weights:** stored locally at `~\khacks-data\imaging_processed\models\pad_ufes_20_resnet18_224`; CC BY 4.0 data: weights may be shared with attribution.
- **Architecture:** torchvision resnet18, ImageNet weights, new linear head
- **Input:** 224 px, colour; whole image resized (aspect ratio not kept)
- **Training:** AdamW wd 1e-4, cosine schedule; seed 2026; device cpu; 21.1 min; torch 2.15.0+cpu
- **Split:** {"train": 1640, "val": 329, "test": 329} (group-aware; test set never used for training or model selection)

## Held-out test results

- Accuracy 0.684 (95% bootstrap CI 0.635–0.736)
- Macro F1 0.596 (CI 0.524–0.659); balanced accuracy 0.659
- Macro one-vs-rest AUROC 0.884 (CI 0.857–0.911)
- Expected calibration error 0.075

| Class | Support | Precision | Sensitivity | Specificity | F1 | AUROC (OvR) |
|---|---|---|---|---|---|---|
| ACK | 104 | 0.863 | 0.663 | 0.951 | 0.750 | 0.907 |
| BCC | 121 | 0.719 | 0.826 | 0.812 | 0.769 | 0.889 |
| MEL | 7 | 0.438 | 1.000 | 0.972 | 0.609 | 0.993 |
| NEV | 35 | 0.651 | 0.800 | 0.949 | 0.718 | 0.965 |
| SCC | 28 | 0.292 | 0.250 | 0.944 | 0.269 | 0.675 |
| SEK | 34 | 0.519 | 0.412 | 0.956 | 0.459 | 0.877 |

## Limitations

- One public dataset; no external validation; performance on other hospitals, devices or populations is unknown.
- Labels as provided by the dataset (no re-adjudication); class imbalance handled only by loss weighting.
- Small test sets give wide confidence intervals; numbers are for comparison between practice runs only.
- CAM/Grad-CAM heatmaps show where evidence for an output lies; they do not show that the output is correct.
- Images are resized without preserving aspect ratio; very different image sizes or modalities are out of scope.

_Generated 2026-12-10 16:03 by imaging/khimg/cards.py from metrics.json and config.json._
