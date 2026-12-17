"""Build imaging/data/imaging_dataset_registry.json and docs/medical_imaging_dataset_portfolio.md.

The registry facts (licence, access route) are written here by hand from the sources named in
each entry; the acquisition columns (files, bytes, integrity failures) are read from the
download manifests in imaging/data/manifests/ and the QC reports in imaging/data/reports/, so a
dataset is only ever shown as DOWNLOADED when a manifest proves it.

Access categories
  A  Open licence (CC-0 / CC BY), direct download, no agreement to accept.
  B  Public, but the provider attaches terms (no redistribution, non-commercial, citation)
     or a click-through that only the user may accept.
  C  Registration, credentialing or a signed data-use agreement is required (user action).
  D  Not usable for this project: licence unresolved, competition-only terms, or too large.

`licence_verified` is true only where the licence or access route was checked against the
provider or the dataset paper during this preparation work (source given). Everything else
must be checked before use.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFESTS = ROOT / "imaging" / "data" / "manifests"
REPORTS = ROOT / "imaging" / "data" / "reports"
OUT_JSON = ROOT / "imaging" / "data" / "imaging_dataset_registry.json"
OUT_MD = ROOT / "docs" / "medical_imaging_dataset_portfolio.md"

D = []


def ds(**kw):
    kw.setdefault("licence_verified", False)
    kw.setdefault("manifest", None)
    kw.setdefault("notes", "")
    D.append(kw)


# ---------------- chest X-ray ----------------
ds(id="montgomery", name="NLM Montgomery County CXR set", modality="chest X-ray", domain="chest_xray",
   size="138 CXRs (80 normal, 58 TB) + left/right lung masks", labels="normal vs TB; lung masks",
   patient_ids="one image per patient", category="B",
   licence="Public research data; NLM README: do not share outside your research group/organisation; cite Jaeger 2014 and Candemir 2014",
   source="https://data.lhncbc.nlm.nih.gov/public/Tuberculosis-Chest-X-ray-Datasets/", licence_verified=True,
   licence_source="imaging/data/source_docs (NLM README PDF)", use="lung segmentation (U-Net) + TB classification",
   manifest="montgomery")
ds(id="shenzhen", name="NLM Shenzhen CXR set", modality="chest X-ray", domain="chest_xray",
   size="662 CXRs (326 normal, 336 TB)", labels="normal vs TB", patient_ids="one image per patient",
   category="B", licence="Same NLM terms as Montgomery (README DOCX)",
   source="https://data.lhncbc.nlm.nih.gov/public/Tuberculosis-Chest-X-ray-Datasets/", licence_verified=True,
   licence_source="imaging/data/source_docs (NLM README DOCX)", use="TB classification (merged with Montgomery as cxr_tb)",
   manifest="shenzhen")
ds(id="nih_chestxray14", name="NIH ChestX-ray14", modality="chest X-ray", domain="chest_xray",
   size="112,120 images, 30,805 patients (~45 GB)", labels="14 NLP-mined findings", patient_ids="yes",
   category="D", licence="Openly available from NIH Clinical Center (Box); cite Wang et al. 2017",
   source="https://nihcc.app.box.com/v/ChestXray-NIHCC", licence_verified=True,
   licence_source="arXiv 2601.19618 data-availability statement",
   use="not downloaded: ~45 GB exceeds the free disk (~10 GB); labels are NLP-mined and noisy",
   notes="Category D only for storage; licence itself is open.")
ds(id="chexpert", name="CheXpert (Stanford AIMI)", modality="chest X-ray", domain="chest_xray",
   size="224,316 radiographs, 65,240 patients", labels="14 observations incl. uncertain", patient_ids="yes",
   category="C", licence="Stanford University Dataset Research Use Agreement; non-commercial research only; no redistribution",
   source="https://aimi.stanford.edu/datasets/chexpert-chest-x-rays", licence_verified=True,
   licence_source="Stanford AIMI shared-datasets page; TFDS catalogue (agreement required before download)",
   use="only if a team member registers and accepts the agreement personally")
ds(id="mimic_cxr", name="MIMIC-CXR / MIMIC-CXR-JPG", modality="chest X-ray", domain="chest_xray",
   size="377,110 images", labels="reports + CheXpert labels", patient_ids="yes", category="C",
   licence="PhysioNet Credentialed Health Data License 1.5.0 + CITI training", source="https://physionet.org/content/mimic-cxr-jpg/",
   licence_verified=True, licence_source="PhysioNet licence page", use="not available without credentialing")
ds(id="vindr_cxr", name="VinDr-CXR", modality="chest X-ray", domain="chest_xray",
   size="18,000 images with radiologist boxes", labels="22 local + 6 global labels", patient_ids="de-identified",
   category="C", licence="PhysioNet Credentialed Health Data License 1.5.0 (DUA: no sharing, research/education only)",
   source="https://physionet.org/content/vindr-cxr/1.0.0/", licence_verified=True,
   licence_source="VinDr-CXR paper usage notes (arXiv 2012.15029)", use="not available without credentialing")
ds(id="padchest", name="PadChest (BIMCV)", modality="chest X-ray", domain="chest_xray",
   size="160,000+ images", labels="174 findings", patient_ids="yes", category="C",
   licence="Research use agreement on request; research only; no sharing; no re-identification",
   source="https://bimcv.cipf.es/bimcv-projects/padchest/", licence_verified=True,
   licence_source="arXiv 2601.19618 data-availability statement", use="request needed")
ds(id="siim_acr_pneumothorax", name="SIIM-ACR Pneumothorax", modality="chest X-ray", domain="chest_xray",
   size="~12,000 images with masks", labels="pneumothorax masks", patient_ids="unknown", category="D",
   licence="Competition data (Kaggle) — terms not verified for use outside the competition",
   source="Kaggle competition page", use="not used")

# ---------------- skin ----------------
ds(id="isic2016_task1", name="ISIC 2016 Task 1 (lesion segmentation)", modality="dermoscopy", domain="skin",
   size="900 train + 379 test images with masks", labels="lesion masks", patient_ids="not provided (image-level)",
   category="A", licence="CC-0 (ISIC challenge data page)", source="https://challenge.isic-archive.com/data/",
   licence_verified=True, licence_source="ISIC challenge data page (checked earlier in this preparation)",
   use="lesion segmentation (U-Net) on the official split", manifest="isic2016_task1")
ds(id="pad_ufes_20", name="PAD-UFES-20", modality="smartphone skin photos", domain="skin",
   size="2,298 images, 1,373 patients, 6 classes", labels="ACK, BCC, MEL, NEV, SCC, SEK + metadata",
   patient_ids="yes (patient_id)", category="A", licence="CC BY 4.0 (Mendeley Data); cite Pacheco et al. 2020",
   source="https://data.mendeley.com/datasets/zr7vgbcyr2/1", licence_verified=True,
   licence_source="Mendeley public API record", use="6-class classification with patient-grouped splits",
   manifest="pad_ufes_20")
ds(id="ham10000", name="HAM10000", modality="dermoscopy", domain="skin",
   size="10,015 images, 7 classes", labels="diagnosis + lesion_id", patient_ids="lesion_id",
   category="B", licence="CC BY-NC 4.0; Harvard Dataverse terms of use must be confirmed before download; non-commercial only",
   source="https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/DBW86T", licence_verified=True,
   licence_source="UCF dataset page summarising the Dataverse terms",
   use="not downloaded: the Dataverse terms click-through is the user's to accept")
ds(id="isic2018_2020", name="ISIC 2018–2020 challenge sets", modality="dermoscopy", domain="skin",
   size="10k–33k images", labels="diagnosis", patient_ids="2020: patient_id", category="B",
   licence="Mostly CC BY-NC (check per year on the ISIC data page)", source="https://challenge.isic-archive.com/data/",
   use="not downloaded (non-commercial terms, storage)")

# ---------------- cytology ----------------
ds(id="sipakmed", name="SIPaKMeD", modality="Pap-smear cytology", domain="cytology",
   size="4,049 single cells from 966 cluster images, 5 classes", labels="5 cell classes", patient_ids="not provided",
   category="B", licence="No named licence; may be used for experimental purposes with citation of Plissiti et al., ICIP 2018",
   source="https://www.cs.uoi.gr/~marina/sipakmed.html", licence_verified=True,
   licence_source="SIPaKMeD web page (checked earlier in this preparation)",
   use="5-class cell classification; split grouped by source cluster image", manifest="sipakmed")
ds(id="lbc_hussain", name="Liquid-based cytology Pap smear (Hussain 2019)", modality="LBC cytology", domain="cytology",
   size="963 images, 460 patients, 4 classes (NILM, LSIL, HSIL, SCC)", labels="Bethesda class per image",
   patient_ids="not in file names", category="A", licence="CC BY 4.0 (Mendeley Data)",
   source="https://data.mendeley.com/datasets/zddtpgzv63", licence_verified=True,
   licence_source="Mendeley version comparison page (v2/v3 list CC BY 4.0)",
   use="recommended next download; patient grouping unavailable, so splits can leak between images of one patient")
ds(id="herlev", name="Herlev Pap smear", modality="Pap-smear cytology", domain="cytology",
   size="917 single cells, 7 classes", labels="7 classes", patient_ids="no", category="D",
   licence="Not verified (distributed from a university page without a named licence)", source="DTU / Jantzen et al. 2005",
   use="not used until terms are confirmed")
ds(id="cric", name="CRIC Cervix", modality="Pap-smear cytology", domain="cytology",
   size="400 images, 11,534 classified nuclei", labels="Bethesda classes", patient_ids="unknown", category="C",
   licence="Not verified (registration on the CRIC database site)", source="https://database.cric.com.br",
   use="check terms first")

# ---------------- other research domains (not used) ----------------
for i, n, m, lic, src in [
    ("idrid", "IDRiD (retinal fundus)", "retinal fundus", "Not verified (IEEE DataPort; login needed)", "IEEE DataPort"),
    ("aptos2019", "APTOS 2019 blindness detection", "retinal fundus", "Competition rules (Kaggle) — not verified", "Kaggle"),
    ("busi", "Breast Ultrasound Images (BUSI)", "breast ultrasound", "Not verified (Data in Brief 2020)", "Al-Dhabyani et al. 2020"),
    ("camus", "CAMUS echocardiography", "cardiac ultrasound", "Not verified (registration on the challenge site)", "CREATIS"),
    ("pcam", "PatchCamelyon", "histopathology", "Not verified (reported CC0)", "github.com/basveeling/pcam"),
    ("breakhis", "BreakHis", "histopathology", "Not verified (request form)", "UFPR"),
]:
    ds(id=i, name=n, modality=m, domain="research_other", size="see source", labels="see source",
       patient_ids="see source", category="D" if "Kaggle" in src else "C", licence=lic, source=src,
       use="research reference only; not downloaded or used")


def load_manifest(name):
    if not name:
        return None
    p = MANIFESTS / f"{name}.json"
    if not p.exists():
        return None
    m = json.loads(p.read_text(encoding="utf-8"))
    files = m.get("files", [])
    fails = m.get("integrity_failures", 0)
    fails = len(fails) if isinstance(fails, list) else int(fails or 0)
    n = int(m.get("files_count", len(files)))
    nbytes = int(m.get("total_bytes", sum(int(f.get("bytes", 0) or 0) for f in files)))
    return {"manifest": f"imaging/data/manifests/{name}.json", "files": n, "bytes": nbytes,
            "integrity_failures": fails, "retrieved_utc": m.get("retrieved_utc"),
            "complete": n > 0 and fails == 0}


def load_qc(name):
    p = REPORTS / f"{name}_qc.json"
    if not p.exists():
        return None
    q = json.loads(p.read_text(encoding="utf-8"))
    keep = {k: q[k] for k in ("images_indexed", "images_decoded_ok", "corrupt_or_missing_count",
                              "exact_duplicate_files_count", "near_duplicate_pixel_hash_count", "groups_count",
                              "class_counts", "mask_present_and_aligned_count", "mask_missing_or_misaligned_count")
            if k in q}
    keep["report"] = f"imaging/data/reports/{name}_qc.json"
    return keep


def main():
    out = []
    for d in D:
        man = load_manifest(d["manifest"])
        qc = load_qc(d["id"])
        if man and man["complete"] and man["integrity_failures"] == 0:
            status = "DOWNLOADED"
        elif man:
            status = "PARTIAL DOWNLOAD"
        elif d["domain"] == "research_other":
            status = "REFERENCE ONLY"
        elif d["category"] == "C":
            status = "ACCESS REQUIRED"
        elif d["category"] == "D":
            status = "NOT USED"
        else:
            status = "NOT DOWNLOADED"
        out.append({**d, "acquisition_status": status, "acquisition": man, "qc": qc})
    reg = {"schema": "khacks-imaging-registry/1", "generated": time.strftime("%Y-%m-%d %H:%M %z"),
           "categories": {"A": "open licence, direct download", "B": "public with provider terms / click-through",
                          "C": "registration, credentialing or signed DUA", "D": "not usable here"},
           "policy": "Patient-level images stay on the laptop (~/khacks-data/imaging_raw); never uploaded to AI or hosting services; NLM sets are refused in Colab.",
           "datasets": out}
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    write_md(reg)
    print(f"registry: {len(out)} datasets -> {OUT_JSON}")
    for r in out:
        print(f"  {r['id']:<22} {r['category']}  {r['acquisition_status']}")


def gb(b):
    return f"{b / 2**30:.2f} GB" if b >= 2**30 else f"{b / 2**20:.1f} MB"


def write_md(reg):
    L = ["# Medical imaging dataset portfolio", "",
         f"_Generated {reg['generated']} by `imaging/scripts/build_registry.py` from the registry entries and the download manifests. Do not edit by hand._", "",
         "## Access categories", ""]
    L += [f"- **{k}** — {v}" for k, v in reg["categories"].items()]
    L += ["", f"**Data policy:** {reg['policy']}", "",
          "`Licence checked` = yes only where the terms were read at the provider or in the dataset paper during this preparation. Anything marked no must be checked before use.", ""]
    for dom, title in [("chest_xray", "Chest X-ray"), ("skin", "Skin"), ("cytology", "Cytology"),
                       ("research_other", "Retinal, ultrasound and histopathology (research reference)")]:
        L += [f"## {title}", "", "| Dataset | Cat. | Status | Size | Licence / terms | Licence checked | Use here |",
              "|---|---|---|---|---|---|---|"]
        for r in reg["datasets"]:
            if r["domain"] != dom:
                continue
            st = r["acquisition_status"]
            if r["acquisition"]:
                a = r["acquisition"]
                st += f" ({a['files']} files, {gb(a['bytes'])}, {a['integrity_failures']} integrity failures)"
            L.append(f"| {r['name']} | {r['category']} | {st} | {r['size']} | {r['licence']} | "
                     f"{'yes' if r['licence_verified'] else 'no'} | {r['use']} |")
        L.append("")
    L += ["## Sources checked", ""]
    for r in reg["datasets"]:
        if r["licence_verified"]:
            L.append(f"- {r['name']}: {r['source']} — {r.get('licence_source', '')}")
    L += ["", "## What a team member must do personally", "",
          "- CheXpert: register at Stanford AIMI and accept the research-use agreement (non-commercial).",
          "- MIMIC-CXR / VinDr-CXR: PhysioNet credentialing + CITI training, then sign the credentialed licence.",
          "- HAM10000: read and accept the Harvard Dataverse terms of use (non-commercial).",
          "- Nothing here was accepted or signed on anyone's behalf.", ""]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
