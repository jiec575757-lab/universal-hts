#!/usr/bin/env python3
"""Deterministic release zip packager for universal-hts (excludes __pycache__, .git, caches)."""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "universal-hts"
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".git", ".DS_Store"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Package universal-hts skill into a clean pinned .zip archive.")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()

    manifest = json.loads((SKILL_DIR / "manifest.json").read_text(encoding="utf-8"))
    ver = manifest["version"]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = args.out_dir / f"universal-hts-{ver}.zip"

    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(SKILL_DIR.rglob("*")):
            if not fp.is_file():
                continue
            if any(part in SKIP_PARTS for part in fp.parts) or fp.suffix in {".pyc", ".pyo"}:
                continue
            arcname = Path("universal-hts") / fp.relative_to(SKILL_DIR)
            zf.write(fp, arcname.as_posix())
            count += 1

    print(f"[package_release] Packed {count} files -> {zip_path} ({zip_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
