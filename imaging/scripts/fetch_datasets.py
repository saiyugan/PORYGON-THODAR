"""Download the openly licensed imaging datasets used for K! Hacks pre-event
preparation, straight from their original publishers, and write SHA-256
manifests.

Runs on the team laptop only (raw images stay out of OneDrive and out of any
cloud service). Uses curl.exe for transfers because Windows Python's urllib
fails TLS on this machine.

  venv\\Scripts\\python.exe imaging\\scripts\\fetch_datasets.py <dataset> [...]
  datasets: montgomery shenzhen isic2016_task1 pad_ufes_20 sipakmed

Nothing is ever deleted. Files that already exist with the expected size and
hash are skipped, so the script can be re-run safely after an interruption.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

RAW = Path(os.environ.get("KHACKS_IMAGING_RAW", Path.home() / "khacks-data" / "imaging_raw"))
MANIFESTS = Path(__file__).resolve().parents[1] / "data" / "manifests"
UA = "Mozilla/5.0 (K-Hacks dataset fetch; research use)"

NLM = "https://data.lhncbc.nlm.nih.gov/public/Tuberculosis-Chest-X-ray-Datasets/"
ISIC16 = "https://isic-archive.s3.amazonaws.com/challenges/2016/"
UOI = "https://www.cs.uoi.gr/~marina/SIPAKMED/"


def curl(url: str, dest: Path | None = None, resume: bool = True) -> bytes | None:
    args = ["curl.exe" if os.name == "nt" else "curl", "-sSL", "--fail", "--retry", "5",
            "--retry-delay", "3", "-A", UA]
    if dest is None:
        return subprocess.run(args + [url], check=True, capture_output=True).stdout
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    if resume and part.exists():
        args += ["-C", "-"]
    subprocess.run(args + ["-o", str(part), url], check=True)
    part.replace(dest)  # rename, not delete
    return None


def digest(path: Path) -> tuple[str, str]:
    md5, sha = hashlib.md5(), hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            md5.update(chunk)
            sha.update(chunk)
    return md5.hexdigest(), sha.hexdigest()


def s3_list(base: str, prefix: str) -> list[dict]:
    """The NLM site is an S3-style listing: <folder>/index.json per prefix."""
    out = []
    data = json.loads(curl(base + prefix + "index.json"))
    root = data["Prefix"]
    for c in data.get("Contents") or []:
        key = c["Key"]
        if key in ("index.html", "index.json"):
            continue
        out.append({"rel": prefix + key, "url": base + prefix + key, "size": c["Size"],
                    "etag": (c.get("ETag") or "").strip('"')})
    for p in data.get("CommonPrefixes") or []:
        sub = p["Prefix"]
        sub = sub[len(root):] if sub.startswith(root) else sub
        out += s3_list(base, prefix + sub)
    return out


def fetch_list(name: str, items: list[dict], dest_root: Path, source: dict) -> dict:
    files, bad = [], 0
    for i, it in enumerate(items, 1):
        dest = dest_root / it["rel"]
        ok = dest.exists() and (it.get("size") is None or dest.stat().st_size == it["size"])
        if not ok:
            curl(it["url"], dest)
        md5, sha = digest(dest)
        etag = it.get("etag") or ""
        if it.get("sha256"):
            check = "sha256-publisher-match" if sha == it["sha256"] else "SHA256-PUBLISHER-MISMATCH"
        elif etag and "-" not in etag:
            check = "md5-etag-match" if md5 == etag else "MD5-ETAG-MISMATCH"
        elif it.get("size") is not None:
            check = "size-match" if dest.stat().st_size == it["size"] else "SIZE-MISMATCH"
        else:
            check = "local-hash-only"
        bad += check.isupper()
        files.append({"path": it["rel"], "bytes": dest.stat().st_size, "sha256": sha, "check": check})
        if i % 100 == 0:
            print(f"  {name}: {i}/{len(items)}", flush=True)
    man = {"dataset": name, "source": source, "local_root": str(dest_root),
           "retrieved_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "files_count": len(files), "total_bytes": sum(f["bytes"] for f in files),
           "integrity_failures": bad, "files": files}
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    (MANIFESTS / f"{name}.json").write_text(json.dumps(man, indent=1))
    print(f"{name}: {len(files)} files, {man['total_bytes']/1e6:.1f} MB, integrity failures {bad}")
    return man


def extract(zpath: Path, into: Path) -> None:
    marker = into / (".extracted_" + zpath.name)
    if marker.exists():
        return
    into.mkdir(parents=True, exist_ok=True)
    if zpath.suffix == ".zip":
        with zipfile.ZipFile(zpath) as z:
            z.extractall(into)
    elif zpath.suffix == ".7z":
        import py7zr
        with py7zr.SevenZipFile(zpath) as z:
            z.extractall(into)
    marker.write_text("ok")


def nlm(name: str, folder: str) -> None:
    items = s3_list(NLM, folder)
    src = {"publisher": "U.S. National Library of Medicine (LHNCBC)", "url": NLM + folder,
           "licence": "See NLM ReadMe in the download (public research dataset; cite Jaeger et al. 2014)"}
    fetch_list(name, [dict(it, rel=it["rel"][len(folder):]) for it in items], RAW / name, src)


def zips(name: str, urls: list, src: dict) -> None:
    items = [u if isinstance(u, dict) else {"rel": "_downloads/" + u.rsplit("/", 1)[1], "url": u, "size": None}
             for u in urls]
    fetch_list(name, items, RAW / name, src)
    for it in items:
        if it["rel"].endswith((".zip", ".7z")):
            extract(RAW / name / it["rel"], RAW / name / "extracted")


def main(names: list[str]) -> None:
    for n in names:
        if n == "montgomery":
            nlm("montgomery", "Montgomery-County-CXR-Set/MontgomerySet/")
        elif n == "shenzhen":
            nlm("shenzhen", "Shenzhen-Hospital-CXR-Set/")
        elif n == "isic2016_task1":
            zips(n, [ISIC16 + f for f in ("ISBI2016_ISIC_Part1_Training_Data.zip",
                                          "ISBI2016_ISIC_Part1_Training_GroundTruth.zip",
                                          "ISBI2016_ISIC_Part1_Test_Data.zip",
                                          "ISBI2016_ISIC_Part1_Test_GroundTruth.zip")],
                 {"publisher": "International Skin Imaging Collaboration (ISIC)",
                  "url": "https://challenge.isic-archive.com/data/#2016", "licence": "CC-0 (Task 1, per ISIC data page)"})
        elif n == "sipakmed":
            zips(n, [UOI + f"im_{c}.7z" for c in ("Superficial-Intermediate", "Parabasal", "Koilocytotic",
                                                   "Metaplastic", "Dyskeratotic")],
                 {"publisher": "University of Ioannina (Plissiti et al., ICIP 2018)",
                  "url": "https://www.cs.uoi.gr/~marina/sipakmed.html",
                  "licence": "No named licence; 'can be used for experimental purposes with the request to cite' the ICIP 2018 paper"})
        elif n == "pad_ufes_20":
            meta = json.loads(curl("https://data.mendeley.com/public-api/datasets/zr7vgbcyr2"))
            items = [{"rel": "_downloads/" + f["filename"], "url": f["content_details"]["download_url"],
                      "size": f["size"], "sha256": f["content_details"]["sha256_hash"]} for f in meta["files"]]
            zips(n, items, {"publisher": "Universidade Federal do Espirito Santo (Mendeley Data)",
                           "url": "https://data.mendeley.com/datasets/zr7vgbcyr2/1", "licence": "CC BY 4.0"})
        else:
            raise SystemExit(f"unknown dataset {n}")


if __name__ == "__main__":
    main(sys.argv[1:])
