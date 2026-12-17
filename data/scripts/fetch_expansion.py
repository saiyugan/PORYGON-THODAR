"""Expansion downloader: full open-access PhysioNet record sets (beyond the
Tier 2 pilots), using exactly the same safety rules as ``fetch_pilot.py``:
original PhysioNet URL only, every file checked against the project's own
SHA256SUMS.txt, size caps, ``.part`` files renamed only after a match,
nothing ever deleted.

Datasets go to their own ``*_full`` folders and manifests, so the original
pilot folders and manifests are never touched.

    python data/scripts/fetch_expansion.py                  # all
    python data/scripts/fetch_expansion.py mitbih_arrhythmia_full
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_pilot as fp  # noqa: E402

PLAN = Path(__file__).resolve().parent / "expansion_plan.json"


def expand_files(ds: dict) -> dict:
    """Fill ds['files'] from the publisher's SHA256SUMS.txt with include_regex."""
    if "include_regex" not in ds:
        return ds
    out_dir = fp.RAW_DIR / ds["id"]
    sums = out_dir / "SHA256SUMS.txt"
    fp.curl_download(ds["base_url"] + "SHA256SUMS.txt", sums, 50 * 1024 * 1024)
    pat = re.compile(ds["include_regex"])
    names = sorted(n for n in fp.parse_sha256sums(sums) if pat.match(n))
    if not names:
        raise fp.PilotError(f"{ds['id']}: include_regex matched nothing")
    return dict(ds, files=names)


def main(argv: list[str]) -> int:
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    sel = [a for a in argv if not a.startswith("--")]
    datasets = [d for d in plan["datasets"] if not sel or d["id"] in sel]
    total, failures = 0, []
    for ds in datasets:
        try:
            _, total = fp.fetch_dataset(expand_files(ds), plan["limits"], total, False)
        except fp.PilotError as exc:
            failures.append(str(exc))
            print(f"   FAILED: {exc}")
    print(f"\nTotal bytes (this run): {total:,}")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
