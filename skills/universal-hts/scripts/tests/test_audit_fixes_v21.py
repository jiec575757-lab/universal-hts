"""Regression tests locking down ALL 5 critical issues identified in the dbebecc audit."""
from __future__ import annotations

import copy
import csv
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from ase import Atoms
from ase.build import bulk
from ase.io import write

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
RUN_HTS = SCRIPTS_DIR / "run_hts.py"
INGEST_RECIPE = SCRIPTS_DIR / "ingest_recipe.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.evaluator_base import BaseHTSEvaluator, MetricContractError, load_evaluator
from lib.funnel_runner import aggregate_funnel_master, run_sharded_funnel
from lib.pool_hygiene import clean_crystal_pool
from lib.recipe_loader import load_recipe
from lib.sentinel_bench import compute_sentinel_scoreboard
from lib.universal_qa import evaluate_universal_qa


# --- Issue 1: Physical metric mislabeling MUST be blocked ---

def test_issue1_vasp_and_qe_refuse_ferroelectric_polarization_mislabeling():
    fe_recipe = load_recipe(RECIPES_DIR / "ferroelectric_polar.yaml")
    # VASP/QE static SCF plugins only compute band_gap_eV / total_energy_eV -> MUST reject spontaneous_polarization_uC_cm2!
    with pytest.raises(MetricContractError, match="Physical metric mismatch"):
        load_evaluator("vasp_hpc", fe_recipe)
    with pytest.raises(MetricContractError, match="Physical metric mismatch"):
        load_evaluator("qe_hpc", fe_recipe)
    with pytest.raises(MetricContractError, match="Physical metric mismatch"):
        load_evaluator("ase_mlip", fe_recipe)
    # Demo stub MUST be blocked without explicit --allow-demo
    with pytest.raises(MetricContractError, match="DEMO-ONLY"):
        load_evaluator("builtin_demo", fe_recipe, allow_demo=False)


def test_issue1_scaffolded_evaluator_never_fabricates_fake_scores(tmp_path):
    proj_dir = tmp_path / "fe_proj"
    p = subprocess.run(
        [sys.executable, str(INGEST_RECIPE), "--recipe", str(RECIPES_DIR / "ferroelectric_polar.yaml"), "--out-dir", str(proj_dir)],
        text=True, capture_output=True,
    )
    assert p.returncode == 0
    # Issue 5 fix: sentinel_pool.csv template must be pre-created!
    sent_csv = proj_dir / "sentinel" / "sentinel_pool.csv"
    assert sent_csv.is_file()
    sent_rows = list(csv.DictReader(sent_csv.open(encoding="utf-8")))
    assert len(sent_rows) >= 2 and any(r["formula"] == "BaTiO3" for r in sent_rows)

    # Generated evaluator test must pass (verifying it raises NotImplementedError until wired)
    pt = subprocess.run([sys.executable, "-m", "pytest", str(proj_dir / "test_evaluator.py"), "-q"], text=True, capture_output=True)
    assert pt.returncode == 0


# --- Issue 2: Sentinel calibration & QA misjudgments MUST be fixed ---

def test_issue2_sentinel_rejects_empty_and_unlabeled_sets():
    recipe = load_recipe(RECIPES_DIR / "finite_temp_bandgap.yaml")

    sb_empty = compute_sentinel_scoreboard([], recipe)
    assert sb_empty["calibration_passed"] is False
    assert any("EMPTY_SENTINEL_SET" in msg for msg in sb_empty["issues"])

    sb_unlabeled = compute_sentinel_scoreboard(
        [{"material_id": "m1", "status": "OK", "all_converged": True, "expected_label": "", "pred_label": "positive"}],
        recipe,
    )
    assert sb_unlabeled["calibration_passed"] is False
    assert any("INSUFFICIENT_LABELED_POSITIVES" in msg for msg in sb_unlabeled["issues"])
    assert any("INSUFFICIENT_LABELED_NEGATIVES" in msg for msg in sb_unlabeled["issues"])


def test_issue2_funnel_blocks_launch_without_passed_sentinel(tmp_path):
    recipe_p = RECIPES_DIR / "finite_temp_bandgap.yaml"
    cif_p = tmp_path / "Si.cif"
    write(str(cif_p), bulk("Si", "diamond", a=5.43))
    pool_csv = tmp_path / "clean_pool.csv"
    with pool_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["material_id", "formula", "chemsys", "sg_symbol", "cif_path"])
        w.writeheader()
        w.writerow({"material_id": "m1", "formula": "Si", "chemsys": "Si", "sg_symbol": "Fd-3m", "cif_path": str(cif_p)})

    # Without sentinel_scoreboard.json and without --skip-sentinel-gate -> MUST fail with exit 1!
    p_blocked = subprocess.run(
        [
            sys.executable, str(RUN_HTS), "funnel",
            "--recipe", str(recipe_p), "--pool", str(pool_csv),
            "--evaluator", "builtin_demo", "--allow-demo",
            "--out-dir", str(tmp_path / "funnel"),
        ],
        text=True, capture_output=True,
    )
    assert p_blocked.returncode == 1
    assert "sentinel" in p_blocked.stderr.lower()


def test_issue2_qa_rejects_missing_safety_metrics_and_accepts_clean_tier1_filtered():
    recipe = load_recipe(RECIPES_DIR / "finite_temp_bandgap.yaml")

    # 1) Missing dmin_ratio / max_strain_pct MUST fail G3 & G4 (never silently skipped!)
    missing_rows = [{
        "material_id": "m1", "formula": "BaO", "status": "OK",
        "tier1_converged": True, "tier2_ran": True, "all_converged": True,
        "target_value": 140.0, "dEg_100_500_meV": 140.0, "label": "positive",
        "min_dmin_ratio": "", "max_strain_pct": "",
    }]
    rep_miss = evaluate_universal_qa(missing_rows, recipe)
    assert rep_miss["overall"] == "FAIL"
    assert rep_miss["gates"]["G3_NO_COLLISION"]["status"] == "FAIL"
    assert rep_miss["gates"]["G4_SAME_PHASE"]["status"] == "FAIL"

    # 2) Mix of 1 cleanly Tier-1-filtered row + 1 valid Tier-2 row MUST PASS (Tier-1 elimination is NOT a failure!)
    mixed_rows = [
        {
            "material_id": "m_t1", "formula": "Si", "status": "OK",
            "tier1_converged": True, "tier2_ran": False, "all_converged": True,
            "target_value": "", "dEg_100_500_meV": "", "label": "filtered_tier1",
            "min_dmin_ratio": 0.94, "max_strain_pct": 1.1,
        },
        {
            "material_id": "m_t2", "formula": "BaO", "status": "OK",
            "tier1_converged": True, "tier2_ran": True, "all_converged": True,
            "target_value": 142.0, "dEg_100_500_meV": 142.0, "label": "positive",
            "min_dmin_ratio": 0.93, "max_strain_pct": 1.8,
        },
    ]
    rep_ok = evaluate_universal_qa(mixed_rows, recipe)
    assert rep_ok["overall"] == "PASS"
    assert rep_ok["n_tier1_filtered"] == 1
    assert rep_ok["n_tier2_evaluated"] == 1


# --- Issue 3: Pool deduplication MUST NOT merge Si2O3 vs Si3O2 or distinct same-SG polymorphs ---

def test_issue3_pool_dedup_keeps_si2o3_and_si3o2_and_distinct_same_sg_structures(tmp_path):
    recipe = load_recipe(RECIPES_DIR / "thermoelectric_zt.yaml")  # deduplicate_by_chemsys_sg: true
    raw_dir = tmp_path / "cifs"
    raw_dir.mkdir()

    # Exact audit reproduction: both P1 with 5 atoms in primitive cell, same chemsys O-Si, DIFFERENT stoichiometry!
    cell = np.array([[5.1, 0.2, 0.0], [0.1, 5.4, 0.3], [0.0, 0.2, 5.8]])
    pos = np.array([[0.05, 0.10, 0.15], [0.42, 0.18, 0.55], [0.75, 0.63, 0.22], [0.28, 0.81, 0.72], [0.66, 0.35, 0.88]])

    si2o3 = Atoms("Si2O3", cell=cell, scaled_positions=pos, pbc=True)
    si3o2 = Atoms("Si3O2", cell=cell, scaled_positions=pos, pbc=True)
    # Same stoichiometry & same P1 spacegroup as si2o3, but clearly different lattice/geometry!
    si2o3_poly = Atoms("Si2O3", cell=cell * np.array([1.25, 0.85, 1.0]), scaled_positions=pos, pbc=True)
    # True duplicate of si2o3 (identical structure)
    si2o3_dup = si2o3.copy()

    write(str(raw_dir / "c1_Si2O3.cif"), si2o3)
    write(str(raw_dir / "c2_Si3O2.cif"), si3o2)
    write(str(raw_dir / "c3_Si2O3_poly.cif"), si2o3_poly)
    write(str(raw_dir / "c4_Si2O3_dup.cif"), si2o3_dup)

    out_csv = tmp_path / "clean.csv"
    drop_csv = tmp_path / "dropped.csv"
    stats = clean_crystal_pool(raw_dir, recipe, out_csv, dropped_csv=drop_csv)

    kept = list(csv.DictReader(out_csv.open(encoding="utf-8")))
    dropped = list(csv.DictReader(drop_csv.open(encoding="utf-8")))
    assert stats["kept"] == 3  # Si2O3, Si3O2, and distinct Si2O3 polymorph ALL preserved!
    assert stats["dropped"] == 1 and dropped[0]["reason"] == "DUPLICATE_STRUCTURE"
    assert {r["formula"] for r in kept} == {"O3Si2", "O2Si3"}


# --- Issue 4: Fingerprint checkpoint invalidation & multi-shard deferred atomic merge ---

def test_issue4_checkpoint_invalidates_on_threshold_change_and_multishard_defers_merge(tmp_path):
    recipe_a = load_recipe(RECIPES_DIR / "finite_temp_bandgap.yaml")
    recipe_a["funnel"]["positive_threshold"] = 50.0

    recipe_b = copy.deepcopy(recipe_a)
    recipe_b["funnel"]["positive_threshold"] = 200.0  # Changing threshold MUST invalidate old checkpoint!

    cif_p = tmp_path / "Si.cif"
    write(str(cif_p), bulk("Si", "diamond", a=5.43))

    class ThresholdAwareEval(BaseHTSEvaluator):
        EVALUATOR_VERSION = "1.0.0"
        SUPPORTED_METRICS = frozenset({"dEg_100_500_meV"})

        def tier1_evaluate(self, atoms, meta, scratch_dir):
            return {"status": "OK", "converged": True, "tier1_score": 100.0, "pass_tier1": True, "min_dmin_ratio": 0.95, "max_strain_pct": 1.0}

        def tier2_evaluate(self, atoms, meta, tier1_result, scratch_dir):
            thr = float(self.recipe["funnel"]["positive_threshold"])
            val = 100.0
            return {
                "status": "OK", "converged": True, "target_value": val, "dEg_100_500_meV": val,
                "label": "positive" if val > thr else "negative",
                "min_dmin_ratio": 0.95, "max_strain_pct": 1.0,
            }

    rows = [{"material_id": "m1", "formula": "Si", "chemsys": "Si", "sg_symbol": "Fd-3m", "cif_path": str(cif_p)}]
    fdir = tmp_path / "funnel"

    res1 = run_sharded_funnel(rows, ThresholdAwareEval(recipe_a), recipe_a, fdir, scratch_root=tmp_path / "s")
    assert res1[0]["label"] == "positive"

    # Re-run in SAME directory with updated threshold (200.0): MUST recompute and return negative!
    res2 = run_sharded_funnel(rows, ThresholdAwareEval(recipe_b), recipe_b, fdir, scratch_root=tmp_path / "s")
    assert res2[0]["label"] == "negative"
    assert res2[0]["run_fingerprint"] != res1[0]["run_fingerprint"]

    # Multi-shard CLI must NOT write funnel_master.csv during shard execution; merge writes it atomically
    pool_csv = tmp_path / "pool.csv"
    with pool_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["material_id", "formula", "chemsys", "sg_symbol", "cif_path"])
        w.writeheader()
        w.writerow(rows[0])

    ms_dir = tmp_path / "ms_funnel"
    pf = subprocess.run(
        [
            sys.executable, str(RUN_HTS), "funnel",
            "--recipe", str(RECIPES_DIR / "finite_temp_bandgap.yaml"),
            "--pool", str(pool_csv),
            "--evaluator", "builtin_demo", "--allow-demo", "--skip-sentinel-gate",
            "--out-dir", str(ms_dir), "--shard-id", "1", "--num-shards", "2",
        ],
        text=True, capture_output=True,
    )
    assert pf.returncode == 0
    assert not (ms_dir / "funnel_master.csv").exists()
    assert (ms_dir / "shards" / "shard_0001.json").is_file()

    pm = subprocess.run([sys.executable, str(RUN_HTS), "merge", "--out-dir", str(ms_dir)], text=True, capture_output=True)
    assert pm.returncode == 0
    assert (ms_dir / "funnel_master.csv").is_file()
