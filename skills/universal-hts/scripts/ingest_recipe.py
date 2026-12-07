#!/usr/bin/env python3
"""Scaffold a self-contained universal-hts campaign workspace, safe NotImplemented evaluator, and sentinel template."""
from __future__ import annotations

import argparse
import csv
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.recipe_loader import load_recipe

EVALUATOR_TEMPLATE = '''"""Pluggable BaseHTSEvaluator skeleton for campaign '{name}' ({domain}).

SAFETY CONTRACT:
  This generated skeleton raises NotImplementedError until you implement the real domain
  Tier-1 and Tier-2 physics calculators for '{target_metric}' ({target_unit}).
  It will NEVER fabricate volume-based fake scores with converged=True.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from ase import Atoms

_UHTS_SCRIPTS = Path(r"{uhts_scripts}")
if _UHTS_SCRIPTS.is_dir() and str(_UHTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_UHTS_SCRIPTS))

from lib.evaluator_base import BaseHTSEvaluator


class DomainHTSEvaluator(BaseHTSEvaluator):
    EVALUATOR_VERSION = "0.1.0-skeleton"
    SUPPORTED_METRICS = frozenset({{"{target_metric}"}})

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        raise NotImplementedError(
            "Implement Tier-1 calculator ({tier1_engine}) for '{target_metric}' before running production."
        )

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        raise NotImplementedError(
            "Implement Tier-2 calculator ({tier2_engine}) for '{target_metric}' before running production."
        )
'''

TEST_TEMPLATE = '''"""Contract test for scaffolded DomainHTSEvaluator."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from ase.build import bulk

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluator import DomainHTSEvaluator
from lib.recipe_loader import load_recipe


def test_scaffolded_evaluator_declares_metric_and_refuses_unimplemented_run(tmp_path):
    recipe = load_recipe(Path(__file__).resolve().parent / "recipe.yaml")
    ev = DomainHTSEvaluator(recipe)
    ev.validate_metric_contract()
    si = bulk("Si", "diamond", a=5.43)
    with pytest.raises(NotImplementedError):
        ev.tier1_evaluate(si, {"material_id": "test-Si", "formula": "Si"}, tmp_path / "t1")
'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Scaffold a universal-hts campaign workspace from a recipe YAML.")
    parser.add_argument("--recipe", type=Path, required=True, help="Path to recipe YAML.")
    parser.add_argument("--out-dir", type=Path, required=True, help="Target campaign directory.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files.")
    args = parser.parse_args()

    recipe = load_recipe(args.recipe)
    meta = recipe["metadata"]
    funnel = recipe["funnel"]

    out = args.out_dir.resolve()
    for sub in ("pool", "sentinel", "funnel", "qa", "mechanism", "descriptors", "figures", "logs"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    recipe_dst = out / "recipe.yaml"
    if args.force or not recipe_dst.exists():
        shutil.copy2(args.recipe, recipe_dst)

    eval_dst = out / "evaluator.py"
    if args.force or not eval_dst.exists():
        eval_dst.write_text(
            EVALUATOR_TEMPLATE.format(
                name=meta["name"],
                domain=meta["domain"],
                uhts_scripts=str(Path(__file__).resolve().parent),
                target_metric=funnel["target_metric"],
                target_unit=funnel["target_unit"],
                tier1_engine=funnel["tier1"]["engine"],
                tier2_engine=funnel["tier2"]["engine"],
            ),
            encoding="utf-8",
        )

    test_dst = out / "test_evaluator.py"
    if args.force or not test_dst.exists():
        test_dst.write_text(TEST_TEMPLATE, encoding="utf-8")

    # Auto-populate sentinel/sentinel_pool.csv from built-in offline golden sentinels when available;
    # otherwise generate a structured benchmark template from recipe['sentinels']['benchmarks'].
    sent_csv = out / "sentinel" / "sentinel_pool.csv"
    golden_root = Path(__file__).resolve().parent.parent / "references" / "golden_sentinels"
    golden_suite_csv = golden_root / f"{meta['name']}.csv"
    used_golden_sentinels = False

    if args.force or not sent_csv.exists():
        if golden_suite_csv.is_file():
            golden_rows = list(csv.DictReader(golden_suite_csv.open(encoding="utf-8")))
            dst_cifs = out / "sentinel" / "cifs"
            dst_cifs.mkdir(parents=True, exist_ok=True)
            copied_rows: list[dict[str, str]] = []
            for gr in golden_rows:
                src_cif = (golden_root / gr["cif_path"]).resolve()
                if src_cif.is_file():
                    shutil.copy2(src_cif, dst_cifs / src_cif.name)
                    gr = dict(gr)
                    gr["cif_path"] = f"cifs/{src_cif.name}"
                copied_rows.append(gr)
            if copied_rows:
                with sent_csv.open("w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=list(copied_rows[0].keys()))
                    w.writeheader()
                    w.writerows(copied_rows)
                used_golden_sentinels = True

        if not used_golden_sentinels:
            benches = recipe["sentinels"]["benchmarks"]
            with sent_csv.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(
                    f,
                    fieldnames=["material_id", "formula", "spacegroup", "expected_label", "cif_path", "notes"],
                )
                w.writeheader()
                for idx, b in enumerate(benches, start=1):
                    w.writerow({
                        "material_id": f"sentinel_{idx:02d}",
                        "formula": b.get("formula", ""),
                        "spacegroup": b.get("spacegroup", ""),
                        "expected_label": b.get("expected_label", ""),
                        "cif_path": f"REPLACE_WITH_PATH_TO_{b.get('formula', 'STRUCT')}.cif",
                        "notes": b.get("notes", ""),
                    })

    brief_dst = out / "study_brief.md"
    if args.force or not brief_dst.exists():
        sent_note = (
            "Golden sentinel CIFs and reference values were auto-populated into `sentinel/cifs/` and `sentinel/sentinel_pool.csv` — ready for offline Stage 1 calibration."
            if used_golden_sentinels
            else "Populate real CIF paths in `sentinel/sentinel_pool.csv` (or fetch via `run_hts.py fetch`) before running Stage 1 sentinel calibration."
        )
        brief = f"""# Universal HTS Study Brief — {out.name}

- **Date**: {date.today().isoformat()}
- **Recipe**: `{meta['name']}` ({meta['domain']})
- **Goal**: {meta['description']}
- **Target Metric**: `{funnel['target_metric']}` ({funnel['target_unit']})
- **Tier-1 Engine**: `{funnel['tier1']['engine']}` — {funnel['tier1']['description']}
- **Tier-2 Engine**: `{funnel['tier2']['engine']}` — {funnel['tier2']['description']}
- **Companion Skills (External)**: {", ".join(meta.get("companion_skills") or [])}

## Before Running Production
1. Probe & bootstrap dependencies for this recipe: `python3 <skill>/scripts/check_env.py --recipe recipe.yaml` (Tier-1 auto-installable via `--install-python --venv .venv`; Tier-2 MLIPs require explicit `--confirm-heavy`; Tier-3 VASP/QE via `--write-env-template hpc_env.sh`).
2. Implement real `{funnel['target_metric']}` physics in `evaluator.py` (skeleton raises `NotImplementedError` by design).
3. {sent_note}

## Checkpoints
- [ ] Step 0: Recipe dependencies probed & Tier-1/2/3 resolved (`check_env.py --recipe recipe.yaml`)
- [ ] Stage -1 (optional): Public crystal pool fetched (`run_hts.py fetch --source optimade|mp|jarvis`)
- [ ] Stage 0: Pool cleaned (`pool/clean_pool.csv`)
- [ ] Stage 1: Sentinel calibration passed (`sentinel/sentinel_scoreboard.json`)
- [ ] Stage 2: Multi-tier funnel complete & merged (`funnel/funnel_master.csv`)
- [ ] Stage 3: Hard QA gate EXIT 0 (`qa/universal_qa_report.json`)
- [ ] Stages 4–6: Audit report (`qa/audit_log.md`) + specialist companion skills
"""
        brief_dst.write_text(brief, encoding="utf-8")

    print(f"[ingest_recipe] Scaffolded '{meta['name']}' campaign at: {out}")
    print(f"  - Implement real physics in {eval_dst} (skeleton safely raises NotImplementedError)")
    if used_golden_sentinels:
        print(f"  - Auto-populated offline golden sentinel CIFs & ground-truth values -> {sent_csv}")
    else:
        print(f"  - Fill CIF paths in {sent_csv} before running Stage 1 sentinel calibration")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
