#!/usr/bin/env python3
"""Scaffold a self-contained universal-hts campaign workspace and pluggable BaseHTSEvaluator from any recipe."""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.recipe_loader import load_recipe

EVALUATOR_TEMPLATE = '''"""Pluggable BaseHTSEvaluator for campaign '{name}' ({domain}).

Wire your domain-specific Tier-1 proxy and Tier-2 first-principles calculators below.
All sharding, checkpointing, node-local /tmp cleanup, and QA gates are handled by universal-hts.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from ase import Atoms

# Ensure universal-hts scripts/lib is importable when invoked standalone or via run_hts.py
_UHTS_SCRIPTS = Path(r"{uhts_scripts}")
if _UHTS_SCRIPTS.is_dir() and str(_UHTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_UHTS_SCRIPTS))

from lib.evaluator_base import BaseHTSEvaluator


class DomainHTSEvaluator(BaseHTSEvaluator):
    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        # TODO: Replace demo logic with Tier-1 engine ({tier1_engine})
        vol_pa = float(atoms.get_volume() / max(len(atoms), 1))
        return {{
            "status": "OK",
            "converged": True,
            "tier1_score": round(vol_pa * 0.1, 4),
            "pass_tier1": True,
            "min_dmin_ratio": 0.95,
            "max_strain_pct": 1.0,
        }}

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        # TODO: Replace demo logic with Tier-2 engine ({tier2_engine})
        target_key = self.recipe["funnel"]["target_metric"]
        val = float(tier1_result["tier1_score"])
        mode = self.recipe["funnel"]["classification_mode"]
        thr = float(self.recipe["funnel"].get("positive_threshold", 0.0))
        label = ("positive" if val < thr else "negative") if mode == "threshold_lt" else ("positive" if val > thr else "negative")
        return {{
            "status": "OK",
            "converged": True,
            "target_value": val,
            target_key: val,
            "label": label,
            "min_dmin_ratio": float(tier1_result.get("min_dmin_ratio", 0.95)),
            "max_strain_pct": float(tier1_result.get("max_strain_pct", 1.0)),
        }}
'''

TEST_TEMPLATE = '''"""Smoke regression test for generated DomainHTSEvaluator."""
from __future__ import annotations

import sys
from pathlib import Path
from ase.build import bulk

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluator import DomainHTSEvaluator
from lib.recipe_loader import load_recipe


def test_domain_evaluator_contract(tmp_path):
    recipe = load_recipe(Path(__file__).resolve().parent / "recipe.yaml")
    ev = DomainHTSEvaluator(recipe)
    si = bulk("Si", "diamond", a=5.43)
    t1 = ev.tier1_evaluate(si, {"material_id": "test-Si", "formula": "Si"}, tmp_path / "t1")
    assert t1["status"] == "OK" and t1["converged"] is True
    t2 = ev.tier2_evaluate(si, {"material_id": "test-Si", "formula": "Si"}, t1, tmp_path / "t2")
    assert t2["status"] == "OK" and t2["converged"] is True
    assert recipe["funnel"]["target_metric"] in t2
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
                tier1_engine=funnel["tier1"]["engine"],
                tier2_engine=funnel["tier2"]["engine"],
            ),
            encoding="utf-8",
        )

    test_dst = out / "test_evaluator.py"
    if args.force or not test_dst.exists():
        test_dst.write_text(TEST_TEMPLATE, encoding="utf-8")

    brief_dst = out / "study_brief.md"
    if args.force or not brief_dst.exists():
        brief = f"""# Universal HTS Study Brief — {out.name}

- **Date**: {date.today().isoformat()}
- **Recipe**: `{meta['name']}` ({meta['domain']})
- **Goal**: {meta['description']}
- **Target Metric**: `{funnel['target_metric']}` ({funnel['target_unit']})
- **Tier-1 Engine**: `{funnel['tier1']['engine']}` — {funnel['tier1']['description']}
- **Tier-2 Engine**: `{funnel['tier2']['engine']}` — {funnel['tier2']['description']}
- **Companion Skills**: {", ".join(meta.get("companion_skills") or [])}

## Checkpoints
- [ ] Stage 0: Pool cleaned (`pool/clean_pool.csv`)
- [ ] Stage 1: Sentinel calibration approved (`sentinel/sentinel_scoreboard.json`)
- [ ] Stage 2: Multi-tier funnel complete (`funnel/funnel_master.csv`)
- [ ] Stage 3: Hard QA gate EXIT 0 (`qa/universal_qa_report.json`)
- [ ] Stages 4–6: Mechanism, Leak-Free Descriptors & PRL Figures delivered
"""
        brief_dst.write_text(brief, encoding="utf-8")

    print(f"[ingest_recipe] Scaffolded '{meta['name']}' campaign at: {out}")
    print(f"  - Edit {eval_dst} to wire domain calculators, then run Stage 0 -> 3 via run_hts.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
