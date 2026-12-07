"""Regression tests for v2.3.0 core engine upgrades exposed by Seko et al. (PRL 2015) distillation."""
from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

import pytest
from ase import Atoms
from ase.build import bulk
from ase.io import read, write

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CASE_DIR = SCRIPTS_DIR.parent / "references" / "literature_cases" / "seko_2015_prl_kappa_l"
FETCH_SCRIPT = SCRIPTS_DIR / "fetch_structures.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.evaluator_base import BaseHTSEvaluator, MetricContractError, load_evaluator
from lib.funnel_runner import aggregate_funnel_master, run_sharded_funnel
from lib.recipe_loader import load_recipe
from lib.sentinel_bench import compute_sentinel_scoreboard, spearman_rho
from lib.universal_qa import evaluate_universal_qa


class _MockKappaEvaluator(BaseHTSEvaluator):
    EVALUATOR_VERSION = "0.1.0-mock-kappa"
    SUPPORTED_METRICS = frozenset({"kappa_L_300K_WmK"})

    def tier1_evaluate(self, atoms: Atoms, meta: dict, scratch_dir: Path) -> dict:
        v = float(meta["mock_t1"])
        fmin = float(meta.get("mock_fmin", 0.0))
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": v,
            "pass_tier1": True,
            "min_dmin_ratio": 0.96,
            "max_strain_pct": 1.1,
            "diagnostics": {"min_phonon_freq_THz": fmin, "debye_T_K": 250.0},
        }

    def tier2_evaluate(self, atoms: Atoms, meta: dict, tier1_result: dict, scratch_dir: Path) -> dict:
        v = float(meta["mock_t2"])
        return {
            "status": "OK",
            "converged": True,
            "target_value": v,
            "kappa_L_300K_WmK": v,
            "label": self.classify(v),
            "min_dmin_ratio": 0.96,
            "max_strain_pct": 1.1,
            "diagnostics": {"anisotropy_ratio": 1.05},
        }


def test_seko_2015_case_bundle_schema_cifs_and_metric_contract():
    recipe = load_recipe(CASE_DIR / "recipe.yaml")
    assert recipe["metadata"]["name"] == "seko_2015_prl_kappa_l"
    assert recipe["funnel"]["target_metric"] == "kappa_L_300K_WmK"

    sent_csv = CASE_DIR / "sentinels" / "sentinel_pool.csv"
    rows = list(csv.DictReader(sent_csv.open(encoding="utf-8")))
    assert len(rows) == 10
    pos = [r for r in rows if r["expected_label"] == "positive"]
    neg = [r for r in rows if r["expected_label"] == "negative"]
    assert len(pos) == 5 and len(neg) == 5

    for r in rows:
        cif_p = sent_csv.parent / r["cif_path"]
        assert cif_p.is_file(), f"Missing golden sentinel CIF: {cif_p}"
        atoms = read(str(cif_p))
        assert len(atoms) >= 2
        assert float(r["reference_value"]) > 0.0

    # Evaluator loads cleanly and enforces metric contract without running MatterSim
    ev = load_evaluator(CASE_DIR / "evaluator.py", recipe)
    assert "kappa_L_300K_WmK" in ev.SUPPORTED_METRICS

    ferro = load_recipe(SCRIPTS_DIR.parent / "references" / "recipes" / "ferroelectric_polar.yaml")
    with pytest.raises(MetricContractError):
        load_evaluator(CASE_DIR / "evaluator.py", ferro)


def test_relative_cif_paths_diagnostics_flattening_and_classify_helper(tmp_path):
    recipe = load_recipe(CASE_DIR / "recipe.yaml")
    ev = _MockKappaEvaluator(recipe)
    assert ev.classify(1.5) == "positive"
    assert ev.classify(45.0) == "negative"

    # Put CIF in a subdirectory and reference it via a relative path from base_dir
    data_dir = tmp_path / "portable_case"
    (data_dir / "cifs").mkdir(parents=True)
    write(str(data_dir / "cifs" / "si.cif"), bulk("Si", "diamond", a=5.43))

    rows = [
        {"material_id": "m1", "formula": "Si", "cif_path": "cifs/si.cif", "mock_t1": "1.2", "mock_t2": "1.8", "mock_fmin": "-0.01"},
        {"material_id": "m2", "formula": "Si", "cif_path": "cifs/si.cif", "mock_t1": "80.0", "mock_t2": "110.0", "mock_fmin": "0.0"},
    ]
    out_dir = tmp_path / "run"
    res = run_sharded_funnel(rows, ev, recipe, out_dir, force_tier2=True, base_dir=data_dir)
    assert len(res) == 2
    assert all(r["status"] == "OK" for r in res)
    assert res[0]["min_phonon_freq_THz"] == pytest.approx(-0.01)
    assert res[0]["anisotropy_ratio"] == pytest.approx(1.05)

    n = aggregate_funnel_master(out_dir, out_dir / "master.csv")
    assert n == 2
    master_rows = list(csv.DictReader((out_dir / "master.csv").open(encoding="utf-8")))
    assert "min_phonon_freq_THz" in master_rows[0]
    assert "debye_T_K" in master_rows[0]


def test_sentinel_multi_order_log10_mae_spearman_and_reference_validation():
    recipe = load_recipe(CASE_DIR / "recipe.yaml")
    assert spearman_rho([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)

    # Good spanning predictions across 3 orders of magnitude (linear MAE would be huge, log10 MAE small)
    good_records = [
        {"status": "OK", "all_converged": True, "expected_label": "positive", "pred_label": "positive", "tier1_score": 0.9, "target_value": 1.1, "reference_value": 1.0, "elapsed_s": 5.0},
        {"status": "OK", "all_converged": True, "expected_label": "positive", "pred_label": "positive", "tier1_score": 1.8, "target_value": 2.1, "reference_value": 2.2, "elapsed_s": 5.0},
        {"status": "OK", "all_converged": True, "expected_label": "negative", "pred_label": "negative", "tier1_score": 35.0, "target_value": 50.0, "reference_value": 53.0, "elapsed_s": 5.0},
        {"status": "OK", "all_converged": True, "expected_label": "negative", "pred_label": "negative", "tier1_score": 110.0, "target_value": 160.0, "reference_value": 148.0, "elapsed_s": 5.0},
    ]
    sb = compute_sentinel_scoreboard(good_records, recipe)
    assert sb["calibration_passed"] is True
    assert sb["proxy_vs_dft_log10_mae"] < 0.25
    assert sb["proxy_vs_dft_spearman_rho"] == pytest.approx(1.0)
    assert sb["tier2_vs_ref_log10_mae"] < 0.10
    assert sb["tier2_vs_ref_spearman_rho"] == pytest.approx(1.0)

    # Reversed ranking must fail min_spearman_rho
    bad_rank = [dict(r, tier1_score=200.0 - r["tier1_score"]) for r in good_records]
    sb_bad = compute_sentinel_scoreboard(bad_rank, recipe)
    assert sb_bad["calibration_passed"] is False
    assert any("PROXY_SPEARMAN_LOW" in i for i in sb_bad["issues"])


def test_qa_gray_zone_around_nonzero_threshold_and_g6_dynamic_stability():
    recipe = load_recipe(CASE_DIR / "recipe.yaml")
    # positive_threshold = 5.0, gray_zone_abs = 0.5, min_phonon_freq_THz = -0.5
    rows_ok = [
        {
            "material_id": "m1", "formula": "CuCl", "status": "OK", "tier2_ran": True, "all_converged": True,
            "kappa_L_300K_WmK": 0.4, "target_value": 0.4, "label": "positive",
            "min_dmin_ratio": 0.95, "max_strain_pct": 1.2, "min_phonon_freq_THz": -0.05,
        },
        {
            "material_id": "m2", "formula": "BorderMat", "status": "OK", "tier2_ran": True, "all_converged": True,
            "kappa_L_300K_WmK": 4.8, "target_value": 4.8, "label": "positive",
            "min_dmin_ratio": 0.95, "max_strain_pct": 1.2, "min_phonon_freq_THz": 0.0,
        },
    ]
    qa = evaluate_universal_qa(rows_ok, recipe)
    assert qa["overall"] == "PASS"
    assert qa["gates"]["G6_DYNAMIC_STABILITY"]["status"] == "PASS"
    # 4.8 is within 5.0 +/- 0.5 (gray zone), while 0.4 is FAR from 5.0 (must NOT be in gray zone!)
    gz_examples = qa["scientific_audit_notices"]["GRAY_ZONE_SMALL_RESPONSE"]["examples"]
    assert len(gz_examples) == 1 and "BorderMat" in gz_examples[0]

    # Deep imaginary phonon mode (-1.2 THz < -0.5 THz) MUST fail G6_DYNAMIC_STABILITY
    rows_unstable = [dict(rows_ok[0], min_phonon_freq_THz=-1.2)]
    qa_fail = evaluate_universal_qa(rows_unstable, recipe)
    assert qa_fail["overall"] == "FAIL"
    assert qa_fail["gates"]["G6_DYNAMIC_STABILITY"]["status"] == "FAIL"


def test_fetch_structures_fails_safely_when_api_key_env_missing(tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            str(FETCH_SCRIPT),
            "--source",
            "mp",
            "--out-dir",
            str(tmp_path / "mp"),
            "--ids",
            "mp-149",
            "--api-key-env",
            "UNSET_UHTS_KEY_XYZ",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "UNSET_UHTS_KEY_XYZ" in proc.stderr
