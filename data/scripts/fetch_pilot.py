"""Tier 2 pilot downloader for the K! Hacks multi-dataset portfolio.

What it does
------------
* Reads ``pilot_plan.json`` (next to this script).
* For each dataset, downloads the project's own ``SHA256SUMS.txt`` from the
  original PhysioNet URL, then downloads only the listed sample files.
* Every required file must appear in ``SHA256SUMS.txt``; its SHA-256 is
  checked after download. Optional files are skipped if not listed.
* Writes ``data/manifests/<dataset_id>.json`` with source URL, version,
  licence, sizes, local SHA-256, upstream SHA-256 and match status.

Safety rules built in
---------------------
* Original sources only (the plan's ``base_url``); HTTPS with normal
  certificate checks (``curl.exe``/``curl``; TLS verification is never
  disabled).
* Hard size caps from the plan (per file, per dataset, whole pilot).
* Raw files are kept out of cloud-synced folders (see ``default_raw_dir``).
* Never deletes anything. Downloads go to ``<file>.part`` and are renamed
  only after the checksum matches. A mismatching ``.part`` file is left in
  place and reported.
* Prints only file names, sizes and hashes. It never prints data rows.

Usage (from the project root)::

    python data/scripts/fetch_pilot.py              # all datasets in the plan
    python data/scripts/fetch_pilot.py bidmc ptbxl  # selected datasets
    python data/scripts/fetch_pilot.py --dry-run    # show plan, download nothing

Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent


def default_raw_dir() -> Path:
    """Where raw files go.

    ``KHACKS_RAW_DIR`` wins if set. Otherwise, if the project sits inside a
    cloud-synced folder (OneDrive, Dropbox, Google Drive, iCloud), raw files go
    to ``~/khacks-data/raw`` so they are never synced to a cloud service.
    Otherwise they go to ``data/raw`` inside the project.
    """
    env = os.environ.get("KHACKS_RAW_DIR")
    if env:
        return Path(env).expanduser().resolve()
    synced = ("onedrive", "dropbox", "google drive", "googledrive", "icloud")
    if any(s in str(DATA_DIR).lower() for s in synced):
        return Path.home() / "khacks-data" / "raw"
    return DATA_DIR / "raw"


RAW_DIR = default_raw_dir()
MANIFEST_DIR = DATA_DIR / "manifests"
PLAN_PATH = SCRIPT_DIR / "pilot_plan.json"

ALLOWED_PREFIX = "https://physionet.org/files/"


class PilotError(RuntimeError):
    pass


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def display_path(path: Path) -> str:
    """Path with the home folder shown as ~ (keeps user names out of manifests)."""
    try:
        return "~/" + path.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_relpath(rel: str) -> PurePosixPath:
    p = PurePosixPath(rel)
    if p.is_absolute() or any(part in ("..", "") for part in p.parts):
        raise PilotError(f"unsafe relative path in plan: {rel!r}")
    return p


def curl_binary() -> str:
    for name in ("curl.exe", "curl"):
        found = shutil.which(name)
        if found:
            return found
    raise PilotError("curl was not found on PATH")


def curl_download(url: str, dest: Path, max_bytes: int) -> None:
    """Download ``url`` to ``dest`` with TLS verification and a size cap."""
    if not url.startswith(ALLOWED_PREFIX):
        raise PilotError(f"refusing non-original source: {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        curl_binary(), "--fail", "--location", "--silent", "--show-error",
        "--proto", "=https", "--proto-redir", "=https",
        "--max-filesize", str(max_bytes), "--retry", "2",
        "--connect-timeout", "30", "--max-time", "900",
        "--output", str(dest), url,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        msg = (result.stderr or "").strip().splitlines()
        tail = msg[-1] if msg else f"curl exit {result.returncode}"
        raise PilotError(f"download failed ({result.returncode}): {url} :: {tail}")
    if dest.stat().st_size > max_bytes:
        raise PilotError(f"file exceeds cap after download: {url}")


def parse_sha256sums(path: Path) -> dict[str, str]:
    sums: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        name = parts[1].lstrip("*").strip()
        sums[name] = parts[0].lower()
    return sums


def fetch_dataset(ds: dict, limits: dict, running_total: int, dry_run: bool) -> tuple[dict, int]:
    ds_id = ds["id"]
    base = ds["base_url"]
    if not base.endswith("/"):
        raise PilotError(f"{ds_id}: base_url must end with '/'")
    out_dir = RAW_DIR / ds_id
    print(f"\n== {ds_id}  ({base})")

    sums_path = out_dir / "SHA256SUMS.txt"
    if dry_run:
        for rel in ds["files"]:
            print(f"   would fetch {rel}")
        for rel in ds.get("optional", []):
            print(f"   would fetch if listed: {rel}")
        return {}, running_total

    curl_download(base + "SHA256SUMS.txt", sums_path, 50 * 1024 * 1024)
    upstream = parse_sha256sums(sums_path)
    print(f"   SHA256SUMS.txt lists {len(upstream)} files")

    wanted: list[tuple[str, bool]] = [(f, True) for f in ds["files"]]
    wanted += [(f, False) for f in ds.get("optional", [])]

    records = []
    ds_bytes = 0
    for rel, required in wanted:
        relp = safe_relpath(rel)
        expected = upstream.get(rel)
        unlisted_ok = required and ds.get("allow_unlisted_required", False)
        if expected is None and not unlisted_ok:
            if required:
                raise PilotError(f"{ds_id}: required file not in SHA256SUMS.txt: {rel}")
            print(f"   skip (not listed upstream): {rel}")
            continue
        dest = out_dir.joinpath(*relp.parts)
        if expected is None:
            # Publisher's SHA256SUMS.txt does not cover this path. Record our
            # own hash and say plainly that it could not be checked upstream.
            if dest.exists():
                status = "already-present-unverified"
            else:
                part = dest.with_name(dest.name + ".part")
                remaining = min(limits["max_file_bytes"],
                                limits["max_dataset_bytes"] - ds_bytes,
                                limits["max_total_bytes"] - running_total)
                if remaining <= 0:
                    raise PilotError(f"{ds_id}: size cap reached before {rel}")
                curl_download(base + rel, part, remaining)
                os.replace(part, dest)
                status = "downloaded-no-upstream-checksum"
            local = sha256_of(dest)
            size = dest.stat().st_size
            ds_bytes += size
            running_total += size
            if ds_bytes > limits["max_dataset_bytes"] or running_total > limits["max_total_bytes"]:
                raise PilotError(f"{ds_id}: size cap exceeded")
            records.append({"path": rel, "url": base + rel, "bytes": size, "sha256": local,
                            "upstream_sha256": None, "match": None, "status": status})
            print(f"   ok  {rel}  {size:,} B  {status}")
            continue
        if dest.exists() and sha256_of(dest) == expected:
            status = "already-present-verified"
        else:
            part = dest.with_name(dest.name + ".part")
            remaining = min(limits["max_file_bytes"],
                            limits["max_dataset_bytes"] - ds_bytes,
                            limits["max_total_bytes"] - running_total)
            if remaining <= 0:
                raise PilotError(f"{ds_id}: size cap reached before {rel}")
            curl_download(base + rel, part, remaining)
            got = sha256_of(part)
            if got != expected:
                raise PilotError(f"{ds_id}: SHA-256 mismatch for {rel} (left as {part.name})")
            os.replace(part, dest)
            status = "downloaded-verified"
        size = dest.stat().st_size
        ds_bytes += size
        running_total += size
        if ds_bytes > limits["max_dataset_bytes"] or running_total > limits["max_total_bytes"]:
            raise PilotError(f"{ds_id}: size cap exceeded")
        records.append({
            "path": rel,
            "url": base + rel,
            "bytes": size,
            "sha256": expected,
            "upstream_sha256": expected,
            "match": True,
            "status": status,
        })
        print(f"   ok  {rel}  {size:,} B  {status}")

    manifest = {
        "dataset_id": ds_id,
        "source": base,
        "version": ds["version"],
        "licence": ds["licence"],
        "retrieved_at_utc": utc_now(),
        "checksum_source": base + "SHA256SUMS.txt",
        "checksum_file_sha256": sha256_of(sums_path),
        "local_folder": display_path(out_dir),
        "file_count": len(records),
        "total_bytes": ds_bytes,
        "files": records,
        "notes": "Pilot sample only. Raw files stay on this computer; never upload or deploy them.",
    }
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    (MANIFEST_DIR / f"{ds_id}.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"   manifest: data/manifests/{ds_id}.json  ({ds_bytes:,} B)")
    return manifest, running_total


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    selected = [a for a in argv if not a.startswith("--")]
    print(f"Raw data folder: {RAW_DIR}")
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    limits = plan["limits"]
    datasets = plan["datasets"]
    if selected:
        known = {d["id"] for d in datasets}
        unknown = [s for s in selected if s not in known]
        if unknown:
            print(f"unknown dataset id(s): {unknown}; known: {sorted(known)}")
            return 2
        datasets = [d for d in datasets if d["id"] in selected]

    total = 0
    failures = []
    for ds in datasets:
        try:
            _, total = fetch_dataset(ds, limits, total, dry_run)
        except PilotError as exc:
            failures.append(str(exc))
            print(f"   FAILED: {exc}")
    print(f"\nTotal pilot bytes on disk (this run's datasets): {total:,}")
    if failures:
        print("Failures:")
        for f in failures:
            print(f"  - {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
