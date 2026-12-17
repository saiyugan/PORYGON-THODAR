# Medical imaging dataset portfolio

_Generated 2026-12-10 17:17 +0530 by `imaging/scripts/build_registry.py` from the registry entries and the download manifests. Do not edit by hand._

## Access categories

- **A** — open licence, direct download
- **B** — public with provider terms / click-through
- **C** — registration, credentialing or signed DUA
- **D** — not usable here

**Data policy:** Patient-level images stay on the laptop (~/khacks-data/imaging_raw); never uploaded to AI or hosting services; NLM sets are refused in Colab.

`Licence checked` = yes only where the terms were read at the provider or in the dataset paper during this preparation. Anything marked no must be checked before use.

## Chest X-ray

| Dataset | Cat. | Status | Size | Licence / terms | Licence checked | Use here |
|---|---|---|---|---|---|---|
| NLM Montgomery County CXR set | B | DOWNLOADED (554 files, 589.9 MB, 0 integrity failures) | 138 CXRs (80 normal, 58 TB) + left/right lung masks | Public research data; NLM README: do not share outside your research group/organisation; cite Jaeger 2014 and Candemir 2014 | yes | lung segmentation (U-Net) + TB classification |
| NLM Shenzhen CXR set | B | DOWNLOADED (5334 files, 3.54 GB, 0 integrity failures) | 662 CXRs (326 normal, 336 TB) | Same NLM terms as Montgomery (README DOCX) | yes | TB classification (merged with Montgomery as cxr_tb) |
| NIH ChestX-ray14 | D | NOT USED | 112,120 images, 30,805 patients (~45 GB) | Openly available from NIH Clinical Center (Box); cite Wang et al. 2017 | yes | not downloaded: ~45 GB exceeds the free disk (~10 GB); labels are NLP-mined and noisy |
| CheXpert (Stanford AIMI) | C | ACCESS REQUIRED | 224,316 radiographs, 65,240 patients | Stanford University Dataset Research Use Agreement; non-commercial research only; no redistribution | yes | only if a team member registers and accepts the agreement personally |
| MIMIC-CXR / MIMIC-CXR-JPG | C | ACCESS REQUIRED | 377,110 images | PhysioNet Credentialed Health Data License 1.5.0 + CITI training | yes | not available without credentialing |
| VinDr-CXR | C | ACCESS REQUIRED | 18,000 images with radiologist boxes | PhysioNet Credentialed Health Data License 1.5.0 (DUA: no sharing, research/education only) | yes | not available without credentialing |
| PadChest (BIMCV) | C | ACCESS REQUIRED | 160,000+ images | Research use agreement on request; research only; no sharing; no re-identification | yes | request needed |
| SIIM-ACR Pneumothorax | D | NOT USED | ~12,000 images with masks | Competition data (Kaggle) — terms not verified for use outside the competition | no | not used |

## Skin

| Dataset | Cat. | Status | Size | Licence / terms | Licence checked | Use here |
|---|---|---|---|---|---|---|
| ISIC 2016 Task 1 (lesion segmentation) | A | DOWNLOADED (4 files, 842.0 MB, 0 integrity failures) | 900 train + 379 test images with masks | CC-0 (ISIC challenge data page) | yes | lesion segmentation (U-Net) on the official split |
| PAD-UFES-20 | A | DOWNLOADED (4 files, 3.35 GB, 0 integrity failures) | 2,298 images, 1,373 patients, 6 classes | CC BY 4.0 (Mendeley Data); cite Pacheco et al. 2020 | yes | 6-class classification with patient-grouped splits |
| HAM10000 | B | NOT DOWNLOADED | 10,015 images, 7 classes | CC BY-NC 4.0; Harvard Dataverse terms of use must be confirmed before download; non-commercial only | yes | not downloaded: the Dataverse terms click-through is the user's to accept |
| ISIC 2018–2020 challenge sets | B | NOT DOWNLOADED | 10k–33k images | Mostly CC BY-NC (check per year on the ISIC data page) | no | not downloaded (non-commercial terms, storage) |

## Cytology

| Dataset | Cat. | Status | Size | Licence / terms | Licence checked | Use here |
|---|---|---|---|---|---|---|
| SIPaKMeD | B | NOT DOWNLOADED | 4,049 single cells from 966 cluster images, 5 classes | No named licence; may be used for experimental purposes with citation of Plissiti et al., ICIP 2018 | yes | 5-class cell classification; split grouped by source cluster image |
| Liquid-based cytology Pap smear (Hussain 2019) | A | NOT DOWNLOADED | 963 images, 460 patients, 4 classes (NILM, LSIL, HSIL, SCC) | CC BY 4.0 (Mendeley Data) | yes | recommended next download; patient grouping unavailable, so splits can leak between images of one patient |
| Herlev Pap smear | D | NOT USED | 917 single cells, 7 classes | Not verified (distributed from a university page without a named licence) | no | not used until terms are confirmed |
| CRIC Cervix | C | ACCESS REQUIRED | 400 images, 11,534 classified nuclei | Not verified (registration on the CRIC database site) | no | check terms first |

## Retinal, ultrasound and histopathology (research reference)

| Dataset | Cat. | Status | Size | Licence / terms | Licence checked | Use here |
|---|---|---|---|---|---|---|
| IDRiD (retinal fundus) | C | REFERENCE ONLY | see source | Not verified (IEEE DataPort; login needed) | no | research reference only; not downloaded or used |
| APTOS 2019 blindness detection | D | REFERENCE ONLY | see source | Competition rules (Kaggle) — not verified | no | research reference only; not downloaded or used |
| Breast Ultrasound Images (BUSI) | C | REFERENCE ONLY | see source | Not verified (Data in Brief 2020) | no | research reference only; not downloaded or used |
| CAMUS echocardiography | C | REFERENCE ONLY | see source | Not verified (registration on the challenge site) | no | research reference only; not downloaded or used |
| PatchCamelyon | C | REFERENCE ONLY | see source | Not verified (reported CC0) | no | research reference only; not downloaded or used |
| BreakHis | C | REFERENCE ONLY | see source | Not verified (request form) | no | research reference only; not downloaded or used |

## Sources checked

- NLM Montgomery County CXR set: https://data.lhncbc.nlm.nih.gov/public/Tuberculosis-Chest-X-ray-Datasets/ — imaging/data/source_docs (NLM README PDF)
- NLM Shenzhen CXR set: https://data.lhncbc.nlm.nih.gov/public/Tuberculosis-Chest-X-ray-Datasets/ — imaging/data/source_docs (NLM README DOCX)
- NIH ChestX-ray14: https://nihcc.app.box.com/v/ChestXray-NIHCC — arXiv 2601.19618 data-availability statement
- CheXpert (Stanford AIMI): https://aimi.stanford.edu/datasets/chexpert-chest-x-rays — Stanford AIMI shared-datasets page; TFDS catalogue (agreement required before download)
- MIMIC-CXR / MIMIC-CXR-JPG: https://physionet.org/content/mimic-cxr-jpg/ — PhysioNet licence page
- VinDr-CXR: https://physionet.org/content/vindr-cxr/1.0.0/ — VinDr-CXR paper usage notes (arXiv 2012.15029)
- PadChest (BIMCV): https://bimcv.cipf.es/bimcv-projects/padchest/ — arXiv 2601.19618 data-availability statement
- ISIC 2016 Task 1 (lesion segmentation): https://challenge.isic-archive.com/data/ — ISIC challenge data page (checked earlier in this preparation)
- PAD-UFES-20: https://data.mendeley.com/datasets/zr7vgbcyr2/1 — Mendeley public API record
- HAM10000: https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/DBW86T — UCF dataset page summarising the Dataverse terms
- SIPaKMeD: https://www.cs.uoi.gr/~marina/sipakmed.html — SIPaKMeD web page (checked earlier in this preparation)
- Liquid-based cytology Pap smear (Hussain 2019): https://data.mendeley.com/datasets/zddtpgzv63 — Mendeley version comparison page (v2/v3 list CC BY 4.0)

## What a team member must do personally

- CheXpert: register at Stanford AIMI and accept the research-use agreement (non-commercial).
- MIMIC-CXR / VinDr-CXR: PhysioNet credentialing + CITI training, then sign the credentialed licence.
- HAM10000: read and accept the Harvard Dataverse terms of use (non-commercial).
- Nothing here was accepted or signed on anyone's behalf.
