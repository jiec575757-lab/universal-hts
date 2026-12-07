#!/usr/bin/env python3
"""List and schema-validate built-in or user-supplied universal-hts domain recipes."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
RECIPES_DIR = SKILL_ROOT / "references" / "recipes"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.recipe_loader import load_recipe


def main() -> int:
    parser = argparse.ArgumentParser(description="List and validate universal-hts recipes.")
    parser.add_argument("--recipe", type=Path, default=None, help="Validate a single custom recipe YAML.")
    args = parser.parse_args()

    files = [args.recipe] if args.recipe else sorted(RECIPES_DIR.glob("*.yaml"))
    if not files:
        print("FAIL: no recipe YAML files found", file=sys.stderr)
        return 1

    ok_cnt = 0
    for fp in files:
        rec = load_recipe(fp)
        meta = rec["metadata"]
        fun = rec["funnel"]
        print(f"  [OK] {fp.name:28s} | {meta['name']:22s} | metric={fun['target_metric']} ({fun['target_unit']})")
        ok_cnt += 1

    print(f"[list_recipes] Validated {ok_cnt} recipe(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
