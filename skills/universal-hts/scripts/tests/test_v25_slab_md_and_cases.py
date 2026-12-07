"""Regression tests for v2.5.0: vacuum-aware 2D/Slab dedup, G7/G8 QA gates, mean_bias, and Cases #2 & #3 bundles."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest
from ase.build import fcc111
from ase.io import read, write

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CASES_ROOT = SCRIPTS_DIR.parent / "references" / "literature_cases"
CASE_HER = CASES_ROOT / "norskov_2005_her_volcano"
CASE_SE = CASES_ROOT / "kahle_2020_solid_electrolyte_md"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.evaluator_base import MetricContractError, load_evaluator
from lib.pool_hygiene import (
    are_structures_duplicate,
    clean_crystal_pool,
    compute_structure_geometry_signature,
    detect_vacuum_axis,
    standardize_primitive,
)
from lib.recipe_loader import load_recipe
from lib.sentinel_bench import compute_sentinel_scoreboard
from lib.universal_qa import evaluate_universal_qa


def test_vacuum_aware_slab_deduplication_ignores_vacuum_thickness(tmp_path):
    slab_15 = fcc111("Pt", size=(2, 2, 4), a=3.92, vacuum=7.5)
    slab_15.pbc = (True, True, True)
    slab_22 = fcc111("Pt", size=(2, 2, 4), a=3.92, vacuum=11.0)
    slab_22.pbc = (True, True, True)
    slab_au = fcc111("Au", size=(2, 2, 4), a=4.08, vacuum=7.5)
    slab_au.pbc = (True, True, True)

    assert detect_vacuum_axis(slab_15) == 2
    assert detect_vacuum_axis(slab_22) == 2

    # standardize_primitive must preserve slab cell instead of collapsing orientation
    prim_15, _, _, _ = standardize_primitive(slab_15)
    assert len(prim_15) == len(slab_15)

    sig_15 = compute_structure_geometry_signature(slab_15)
    sig_22 = compute_structure_geometry_signature(slab_22)
    assert sig_15["is_slab_2d"] is True and sig_22["is_slab_2d"] is True
    assert are_structures_duplicate(sig_15, sig_22) is True

    # Full Stage 0 clean_crystal_pool must deduplicate Pt(15 A vac) vs Pt(22 A vac), keeping 1 Pt + 1 Au
    raw_dir = tmp_path / "slabs"
    raw_dir.mkdir()
    write(str(raw_dir / "pt_15.cif"), slab_15)
    write(str(raw_dir / "pt_22.cif"), slab_22)
    write(str(raw_dir / "au_15.cif"), slab_au)

    recipe = load_recipe(CASE_HER / "recipe.yaml")
    stats = clean_crystal_pool(raw_dir, recipe, tmp_path / "clean.csv", dropped_csv=tmp_path / "dropped.csv")
    assert stats["scanned"] == 3
    assert stats["kept"] == 2
    assert stats["dropped"] == 1


def test_qa_gate_g7_adsorbate_integrity_blocks_desorption_and_surface_collapse():
    recipe = load_recipe(CASE_HER / "recipe.yaml")
    good_row = {
        "material_id": "mp-126", "formula": "Pt", "status": "OK", "tier2_ran": True, "all_converged": True,
        "abs_delta_G_opt_eV": 0.11, "target_value": 0.11, "label": "positive",
        "min_dmin_ratio": 0.96, "max_strain_pct": 0.8,
        "adsorbate_desorbed": False, "surface_reconstruction_rms_A": 0.02,
    }
    qa_pass = evaluate_universal_qa([good_row], recipe)
    assert qa_pass["overall"] == "PASS"
    assert qa_pass["gates"]["G7_ADSORBATE_INTEGRITY"]["status"] == "PASS"

    # Desorbed adsorbate MUST fail G7
    qa_desorb = evaluate_universal_qa([dict(good_row, adsorbate_desorbed=True)], recipe)
    assert qa_desorb["overall"] == "FAIL"
    assert qa_desorb["gates"]["G7_ADSORBATE_INTEGRITY"]["status"] == "FAIL"

    # Severe surface reconstruction MUST fail G7
    qa_recon = evaluate_universal_qa([dict(good_row, surface_reconstruction_rms_A=1.15)], recipe)
    assert qa_recon["overall"] == "FAIL"
    assert qa_recon["gates"]["G7_ADSORBATE_INTEGRITY"]["status"] == "FAIL"


def test_qa_gate_g8_host_framework_stability_blocks_melted_md_false_positives():
    recipe = load_recipe(CASE_SE / "recipe.yaml")
    solid_row = {
        "material_id": "mp-985583", "formula": "Li3PS4", "status": "OK", "tier2_ran": True, "all_converged": True,
        "migration_barrier_eV": 0.22, "target_value": 0.22, "label": "positive",
        "min_dmin_ratio": 0.85, "max_strain_pct": 1.2, "host_max_rmsd_A": 0.68,
    }
    qa_ok = evaluate_universal_qa([solid_row], recipe)
    assert qa_ok["overall"] == "PASS"
    assert qa_ok["gates"]["G8_HOST_FRAMEWORK_STABILITY"]["status"] == "PASS"

    # Melted crystal (host RMSD = 2.6 A > 1.5 A) MUST fail G8 even if Ea looks superionic
    melted_row = dict(solid_row, host_max_rmsd_A=2.60)
    qa_melt = evaluate_universal_qa([melted_row], recipe)
    assert qa_melt["overall"] == "FAIL"
    assert qa_melt["gates"]["G8_HOST_FRAMEWORK_STABILITY"]["status"] == "FAIL"


def test_sentinel_scoreboard_exposes_signed_mean_bias():
    recipe = load_recipe(CASE_HER / "recipe.yaml")
    recs = [
        {"status": "OK", "all_converged": True, "expected_label": "positive", "pred_label": "positive", "tier1_score": 0.12, "target_value": 0.10, "reference_value": 0.50, "elapsed_s": 1.0},
        {"status": "OK", "all_converged": True, "expected_label": "negative", "pred_label": "negative", "tier1_score": 0.42, "target_value": 0.40, "reference_value": 0.80, "elapsed_s": 1.0},
        {"status": "OK", "all_converged": True, "expected_label": "negative", "pred_label": "negative", "tier1_score": 0.52, "target_value": 0.50, "reference_value": 0.90, "elapsed_s": 1.0},
    ]
    sb = compute_sentinel_scoreboard(recs, recipe)
    assert sb["proxy_vs_dft_bias"] == pytest.approx(0.02)
    assert sb["tier2_vs_ref_bias"] == pytest.approx(-0.40)


def test_cases_2_and_3_bundles_pass_schema_cifs_and_metric_contracts():
    ferro = load_recipe(SCRIPTS_DIR.parent / "references" / "recipes" / "ferroelectric_polar.yaml")

    for case_dir, expected_metric, expected_n in (
        (CASE_HER, "abs_delta_G_opt_eV", 6),
        (CASE_SE, "migration_barrier_eV", 5),
    ):
        rec = load_recipe(case_dir / "recipe.yaml")
        assert rec["funnel"]["target_metric"] == expected_metric
        sent_csv = case_dir / "sentinels" / "sentinel_pool.csv"
        rows = list(csv.DictReader(sent_csv.open(encoding="utf-8")))
        assert len(rows) == expected_n
        for r in rows:
            cif_p = sent_csv.parent / r["cif_path"]
            assert cif_p.is_file(), f"Missing CIF: {cif_p}"
            assert len(read(str(cif_p))) >= 1

        ev = load_evaluator(case_dir / "evaluator.py", rec)
        assert expected_metric in ev.SUPPORTED_METRICS
        with pytest.raises(MetricContractError):
            load_evaluator(case_dir / "evaluator.py", ferro)
