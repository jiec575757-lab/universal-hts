"""Regression tests for v2.6.0: Stage 5 leak-free Group-CV, Stage 6 PRL vector plotting, and Tier-1 QA refinement."""
from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

import pytest
from ase.build import bulk

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CASE_SEKO = SCRIPTS_DIR.parent / "references" / "literature_cases" / "seko_2015_prl_kappa_l"
RUN_HTS = SCRIPTS_DIR / "run_hts.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.descriptor_cv import (
    compute_periodic_coordination,
    evaluate_polymorph_ranking,
    run_project_descriptor_audit,
)
from lib.prl_plotting import format_formula_latex, render_campaign_summary_figure
from lib.recipe_loader import load_recipe
from lib.universal_qa import evaluate_universal_qa


def test_periodic_coordination_avoids_single_image_primitive_cell_bug():
    # Primitive diamond Si (2 atoms) must yield CN = 4.0 (NOT 1.0!)
    si_prim = bulk("Si", "diamond", a=5.43)
    cn_si = compute_periodic_coordination(si_prim)
    assert cn_si["mean_cn"] == pytest.approx(4.0, abs=0.01)

    # Primitive rocksalt MgO (2 atoms) must yield CN = 6.0 (NOT 1.0!)
    mgo_prim = bulk("MgO", "rocksalt", a=4.21)
    cn_mgo = compute_periodic_coordination(mgo_prim)
    assert cn_mgo["mean_cn"] == pytest.approx(6.0, abs=0.01)


def test_stage5_leakfree_nested_chemsys_group_cv_and_polymorph_ranking(tmp_path):
    sent_csv = CASE_SEKO / "sentinels" / "sentinel_pool.csv"
    out_dir = tmp_path / "desc"
    summary = run_project_descriptor_audit(
        results_csv=sent_csv,
        out_dir=out_dir,
        provenance="strict_0K_static",
        label_col="expected_label",
    )
    assert summary["zero_group_leakage_verified"] is True
    assert summary["n_samples"] == 10
    assert summary["n_unique_groups"] == 10
    assert summary["audit_qa"]["passed"] is True
    lin = summary["models"]["nested_linear_group_cv"]
    assert 0.0 <= lin["roc_auc"] <= 1.0
    assert 0.0 <= lin["pr_auc_ap"] <= 1.0
    assert (out_dir / "descriptor_audit_summary.json").is_file()
    assert (out_dir / "cv_predictions.csv").is_file()

    # Strict polymorph audit: min(Pos) > max(Neg)
    import numpy as np

    poly = evaluate_polymorph_ranking(
        ["PbS", "PbS", "CuCl", "CuCl"],
        np.array([1, 0, 1, 0]),
        np.array([0.9, 0.2, 0.4, 0.8]),
    )
    assert poly["n_polymorph_switch_formulas"] == 2
    assert poly["strict_min_pos_gt_max_neg_count"] == 1
    assert poly["strict_rate"] == pytest.approx(0.5)


def test_stage6_prl_plotting_exports_600dpi_png_pdf_svg_and_passes_qa(tmp_path):
    assert format_formula_latex("BaTiO3") == r"$\mathrm{BaTiO_{3}}$"

    proj = tmp_path / "proj"
    (proj / "sentinel").mkdir(parents=True)
    (proj / "funnel").mkdir(parents=True)
    recipe = load_recipe(CASE_SEKO / "recipe.yaml")

    rows = [
        {"material_id": "m1", "formula": "PbTe", "tier1_score": "0.16", "kappa_L_300K_WmK": "0.64", "target_value": "0.64", "label": "positive"},
        {"material_id": "m2", "formula": "CuCl", "tier1_score": "1.05", "kappa_L_300K_WmK": "1.62", "target_value": "1.62", "label": "positive"},
        {"material_id": "m3", "formula": "Si", "tier1_score": "92.8", "kappa_L_300K_WmK": "105.2", "target_value": "105.2", "label": "negative"},
        {"material_id": "m4", "formula": "AlN", "tier1_score": "95.6", "kappa_L_300K_WmK": "263.5", "target_value": "263.5", "label": "negative"},
    ]
    for sub, fn in (("sentinel", "sentinel_master.csv"), ("funnel", "funnel_master.csv")):
        with (proj / sub / fn).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    res = render_campaign_summary_figure(proj, recipe, stem="Fig1_test")
    assert res["qa"]["passed"] is True
    for fmt in ("png", "pdf", "svg"):
        assert Path(res["paths"][fmt]).is_file()


def test_qa_allows_tier1_filtered_high_strain_while_blocking_tier2_high_strain():
    recipe = load_recipe(SCRIPTS_DIR.parent / "references" / "recipes" / "finite_temp_bandgap.yaml")
    # Tier-1 cleanly filtered out a high-strain crystal (strain=28% > 15%), while Tier-2 hits are clean
    rows = [
        {
            "material_id": "m_bad_t1", "formula": "BaCuS2", "status": "OK",
            "tier1_converged": True, "tier2_ran": False, "all_converged": True,
            "label": "filtered_tier1", "min_dmin_ratio": 1.02, "max_strain_pct": 28.0,
        },
        {
            "material_id": "m_good_t2", "formula": "CuCl", "status": "OK",
            "tier1_converged": True, "tier2_ran": True, "all_converged": True,
            "dEg_100_500_meV": 120.0, "target_value": 120.0, "label": "positive",
            "min_dmin_ratio": 0.96, "max_strain_pct": 2.0,
        },
    ]
    qa = evaluate_universal_qa(rows, recipe)
    assert qa["overall"] == "PASS"
    assert qa["scientific_audit_notices"]["TIER1_REJECTED_SAFETY"]["count"] == 1

    # If the high-strain crystal leaked into Tier-2, G4 MUST FAIL!
    leaked = [dict(rows[1], max_strain_pct=28.0)]
    qa_fail = evaluate_universal_qa(leaked, recipe)
    assert qa_fail["overall"] == "FAIL"
    assert qa_fail["gates"]["G4_SAME_PHASE"]["status"] == "FAIL"


def test_cli_descriptors_and_plot_help():
    for sub in ("descriptors", "plot"):
        proc = subprocess.run([sys.executable, str(RUN_HTS), sub, "--help"], capture_output=True, text=True, check=False)
        assert proc.returncode == 0
