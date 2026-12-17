"""Write docs/file_inventory.md: every project file (size, SHA-256 prefix, last change)
plus a size-only summary of the local data folders. Secrets and build output are skipped
and never read (.env*, .vercel/, node_modules/, dist/, test-results/).

    venv\\Scripts\\python.exe tools\\file_inventory.py
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home() / "khacks-data"
SKIP_DIRS = {"node_modules", "dist", ".vercel", "test-results", "__pycache__", ".git", "_smoke", "screenshots", ".next"}
SKIP_FILES = {".env", ".env.local"}


def files():
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts) or not p.is_file():
            continue
        if p.name in SKIP_FILES or p.name.startswith(".env"):
            continue
        yield p, rel


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def main():
    rows, total, by_top = [], 0, {}
    for p, rel in files():
        b = p.read_bytes()
        total += len(b)
        top = rel.parts[0] if len(rel.parts) > 1 else "(root)"
        by_top[top] = by_top.get(top, 0) + 1
        rows.append(f"| `{rel.as_posix()}` | {human(len(b))} | `{hashlib.sha256(b).hexdigest()[:12]}` | "
                    f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(p.stat().st_mtime))} |")
    L = ["# Project file inventory", "",
         f"_Generated {time.strftime('%Y-%m-%d %H:%M')} by `tools/file_inventory.py`. Skipped (never read): "
         "`.env*`, `.vercel/`, `node_modules/`, `dist/`, `test-results/`, screenshots, caches._", "",
         f"**{len(rows)} files, {human(total)}.** Per top-level folder: " + ", ".join(f"{k} {v}" for k, v in sorted(by_top.items())), "",
         "## Local data folders (outside OneDrive; sizes only, contents never uploaded)", "", "| Folder | Files | Size |", "|---|---|---|"]
    if DATA.exists():
        for d in sorted(x for x in DATA.iterdir() if x.is_dir() and x.name not in ("venv", "venv-dml")):
            n, s = 0, 0
            for f in d.rglob("*"):
                if f.is_file():
                    n += 1
                    s += f.stat().st_size
            L.append(f"| `~/khacks-data/{d.name}` | {n} | {human(s)} |")
    L += ["", "## Project files", "", "| Path | Size | SHA-256 (first 12) | Modified |", "|---|---|---|---|"] + rows + [""]
    (ROOT / "docs" / "file_inventory.md").write_text("\n".join(L), encoding="utf-8")
    print(f"{len(rows)} files, {human(total)}")


if __name__ == "__main__":
    main()
