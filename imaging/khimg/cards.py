"""Model cards and dataset licence facts for the practice baselines."""
from __future__ import annotations

import json
import time
from pathlib import Path

LICENCES = {
    "cxr_tb": "NLM Montgomery + Shenzhen sets: public research data; NLM asks users not to share the data outside "
              "their research group/organisation and to cite Jaeger et al. 2014 and Candemir et al. 2014",
    "montgomery": "NLM Montgomery set: public research data; do not share outside your research group; cite "
                  "Jaeger et al. 2014 and Candemir et al. 2014",
    "isic2016_task1": "ISIC 2016 Task 1: CC-0 (per the ISIC challenge data page)",
    "pad_ufes_20": "PAD-UFES-20: CC BY 4.0 (Mendeley Data); cite Pacheco et al. 2020",
    "sipakmed": "SIPaKMeD: no named licence; 'can be used for experimental purposes' with citation of Plissiti et al., ICIP 2018",
}
WEIGHTS_NOTE = {
    "isic2016_task1": "CC-0 data: weights may be shared with attribution of ISIC.",
    "pad_ufes_20": "CC BY 4.0 data: weights may be shared with attribution.",
}
TASK_TEXT = {
    "cxr_tb": "Chest X-ray: normal vs tuberculosis manifestations (image-level labels from NLM clinical readings).",
    "montgomery": "Chest X-ray lung-field segmentation (left + right lung masks drawn under radiologist supervision).",
    "isic2016_task1": "Dermoscopic skin-lesion segmentation (lesion boundary masks).",
    "pad_ufes_20": "Smartphone skin-lesion images: 6 diagnostic classes (ACK, BCC, MEL, NEV, SCC, SEK).",
    "sipakmed": "Pap-smear single-cell images: 5 cell classes.",
}


def write_card(doc: Path, local: Path, name: str, dataset: str, metrics: dict, config: dict) -> None:
    lic = LICENCES.get(dataset, "see dataset portfolio")
    lines = [
        f"# Model card: {name}", "",
        "**Status:** pre-event PRACTICE BASELINE (K! Hacks 4.0 preparation). Not validated, not a medical device, "
        "not a diagnosis. Use only to rehearse the workflow; any event submission must be disclosed as pre-prepared "
        "(organiser clarification pending).", "",
        f"- **Task:** {TASK_TEXT.get(dataset, dataset)}",
        f"- **Data licence / terms:** {lic}",
        f"- **Weights:** stored locally at `{config.get('weights_local_path', '~/khacks-data/imaging_processed/models/' + name)}`; "
        f"{WEIGHTS_NOTE.get(dataset, 'keep within the team (dataset terms do not cover redistribution of derived weights).')}",
        f"- **Architecture:** {config.get('architecture')}",
        f"- **Input:** {config.get('size')} px, {'greyscale' if config.get('mode') == 'L' else 'colour'}; whole image resized (aspect ratio not kept)",
        f"- **Training:** {config.get('optimizer', config.get('loss'))}; seed {config.get('seed')}; device {config.get('device')}; "
        f"{config.get('train_minutes')} min; torch {config.get('torch')}",
        f"- **Split:** {json.dumps(metrics.get('split_counts'))} (group-aware; test set never used for training or model selection)",
        "", "## Held-out test results", "",
    ]
    if "accuracy" in metrics:
        ci = metrics.get("ci95_bootstrap", {})
        lines += [f"- Accuracy {metrics['accuracy']:.3f} (95% bootstrap CI {fmt(ci.get('accuracy'))})",
                  f"- Macro F1 {metrics['macro_f1']:.3f} (CI {fmt(ci.get('macro_f1'))}); balanced accuracy {metrics['balanced_accuracy']:.3f}"]
        if metrics.get("auroc") is not None:
            lines.append(f"- AUROC {metrics['auroc']:.3f} (CI {fmt(ci.get('auroc'))}); AUPRC {metrics['auprc']:.3f}")
        if metrics.get("auroc_macro_ovr") is not None:
            lines.append(f"- Macro one-vs-rest AUROC {metrics['auroc_macro_ovr']:.3f} (CI {fmt(ci.get('auroc'))})")
        lines.append(f"- Expected calibration error {metrics['calibration']['expected_calibration_error']:.3f}")
        lines += ["", "| Class | Support | Precision | Sensitivity | Specificity | F1 | AUROC (OvR) |", "|---|---|---|---|---|---|---|"]
        for c, v in metrics["per_class"].items():
            lines.append(f"| {c} | {v['support']} | {f(v['precision'])} | {f(v['recall_sensitivity'])} | {f(v['specificity'])} | {f(v['f1'])} | {f(v['auroc_ovr'])} |")
    else:
        lines += [f"- Dice mean {metrics['dice']['mean']:.3f} (median {metrics['dice']['median']:.3f}, 10th percentile {metrics['dice']['p10']:.3f})",
                  f"- IoU mean {metrics['iou']['mean']:.3f}; pooled Dice {metrics['pooled_dice']:.3f}",
                  f"- Pixel sensitivity {metrics['sensitivity']['mean']:.3f}; specificity {metrics['specificity']['mean']:.3f}"]
    lines += ["", "## Limitations", "",
              "- One public dataset; no external validation; performance on other hospitals, devices or populations is unknown.",
              "- Labels as provided by the dataset (no re-adjudication); class imbalance handled only by loss weighting.",
              "- Small test sets give wide confidence intervals; numbers are for comparison between practice runs only.",
              "- CAM/Grad-CAM heatmaps show where evidence for an output lies; they do not show that the output is correct.",
              "- Images are resized without preserving aspect ratio; very different image sizes or modalities are out of scope.",
              "", f"_Generated {time.strftime('%Y-%m-%d %H:%M', time.localtime())} by imaging/khimg/cards.py from metrics.json and config.json._", ""]
    text = "\n".join(lines)
    (doc / "model_card.md").write_text(text, encoding="utf-8")
    (local / "model_card.md").write_text(text, encoding="utf-8")


def f(x):
    return "—" if x is None else f"{x:.3f}"


def fmt(ci):
    return "—" if not ci else f"{ci[0]:.3f}–{ci[1]:.3f}"
