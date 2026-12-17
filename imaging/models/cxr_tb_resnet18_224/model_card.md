# Model card: cxr_tb_resnet18_224

**Status:** pre-event PRACTICE BASELINE (K! Hacks 4.0 preparation). Not validated, not a medical device, not a diagnosis. Use only to rehearse the workflow; any event submission must be disclosed as pre-prepared (organiser clarification pending).

- **Task:** Chest X-ray: normal vs tuberculosis manifestations (image-level labels from NLM clinical readings).
- **Data licence / terms:** NLM Montgomery + Shenzhen sets: public research data; NLM asks users not to share the data outside their research group/organisation and to cite Jaeger et al. 2014 and Candemir et al. 2014
- **Weights:** stored locally at `~\khacks-data\imaging_processed\models\cxr_tb_resnet18_224`; keep within the team (dataset terms do not cover redistribution of derived weights).
- **Architecture:** torchvision resnet18, ImageNet weights, new linear head
- **Input:** 224 px, greyscale; whole image resized (aspect ratio not kept)
- **Training:** AdamW wd 1e-4, cosine schedule; seed 2026; device cpu; 6.5 min; torch 2.15.0+cpu
- **Split:** {"train": 572, "val": 114, "test": 114} (group-aware; test set never used for training or model selection)

## Held-out test results

- Accuracy 0.825 (95% bootstrap CI 0.754–0.895)
- Macro F1 0.822 (CI 0.752–0.886); balanced accuracy 0.823
- AUROC 0.920 (CI 0.868–0.959); AUPRC 0.931
- Expected calibration error 0.102

| Class | Support | Precision | Sensitivity | Specificity | F1 | AUROC (OvR) |
|---|---|---|---|---|---|---|
| normal | 58 | 0.771 | 0.931 | 0.714 | 0.844 | 0.920 |
| tuberculosis | 56 | 0.909 | 0.714 | 0.931 | 0.800 | 0.920 |

## Limitations

- One public dataset; no external validation; performance on other hospitals, devices or populations is unknown.
- Labels as provided by the dataset (no re-adjudication); class imbalance handled only by loss weighting.
- Small test sets give wide confidence intervals; numbers are for comparison between practice runs only.
- CAM/Grad-CAM heatmaps show where evidence for an output lies; they do not show that the output is correct.
- Images are resized without preserving aspect ratio; very different image sizes or modalities are out of scope.

_Generated 2026-12-10 16:14 by imaging/khimg/cards.py from metrics.json and config.json._
