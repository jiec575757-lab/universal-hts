#!/usr/bin/env python3
"""Environment self-check for universal-hts."""
from __future__ import annotations

import importlib
import sys

CORE = ["yaml", "numpy", "ase", "spglib"]


def main() -> int:
    ok = True
    print(f"Python: {sys.version.split()[0]}")
    for pkg in CORE:
        try:
            mod = importlib.import_module(pkg)
            print(f"  - {pkg:10s}: OK ({getattr(mod, '__version__', 'unknown')})")
        except Exception:
            print(f"  - {pkg:10s}: MISSING")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
