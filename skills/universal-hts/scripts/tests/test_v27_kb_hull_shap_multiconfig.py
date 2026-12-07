"""Regression tests for universal-hts v2.7.0:
- Distilled 800-paper literature knowledge index & CLI lookup (`run_hts.py knowledge`)
- Expanded 10-domain recipes & 60+ offline golden sentinel CIF integrity
- pymatgen convex hull (`thermodynamics.py` / `run_hts.py hull`) & G10_THERMODYNAMIC_STABILITY
- Multi-configuration branch evaluation (`BaseHTSEvaluator.build_configuration_summary`)
- G9_POLAR_BRANCH_CONTINUITY gate (metallic path interception & branch discontinuity rejection)
- Stage 5 SHAP / permutation+linear feature attribution export (`feature_attributions.csv`)
"""
from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
SKILL_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.descriptor_cv import run_project_descriptor_audit
from lib.evaluator_base import BaseHTSEvaluator
from lib.knowledge_query import load_knowledge_index, query_knowledge
from lib.recipe_loader import load_recipe
from lib.thermodynamics import compute_e_hull_entries, run_hull_cli
from lib.universal_qa import evaluate_universal_qa


def test_literature_knowledge_index_and_query():
    kb = load_knowledge_index()
    assert kb["coverage"]["total_papers"] == 800
    assert kb["coverage"]["total_domains"] == 12
    assert kb["coverage"]["curated_workflows"] == 36
    assert kb["coverage"]["curated_sentinels"] == 62

    res_d07 = query_knowledge(domain="D07")
    assert res_d07["matched_domain_count"] == 1
    assert "smidt_2020_ferroelectric_pairs" in res_d07["domains"][0]["mapped_recipes"]

    res_tool = query_knowledge(tool="Zeo++")
    assert any(d["domain_id"] == "D11" for d in res_tool["domains"])

    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "run_hts.py"), "knowledge", "--domain", "D06", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = json.loads(proc.stdout)
    assert parsed["matched_domain_count"] == 1
    assert parsed["domains"][0]["domain_id"] == "D06"


def test_all_10_domain_recipes_and_golden_sentinel_cifs_exist():
    recipes_dir = SKILL_DIR / "references" / "recipes"
    recipe_files = sorted(p for p in recipes_dir.glob("*.yaml") if not p.name.startswith("_"))
    assert len(recipe_files) >= 10
    for rf in recipe_files:
        rec = load_recipe(rf)
        assert rec["dependencies"]["tier1_python_core"]

    gs_dir = SKILL_DIR / "references" / "golden_sentinels"
    reg = json.loads((gs_dir / "registry.json").read_text(encoding="utf-8"))
    assert len(reg["crystals"]) >= 60
    for key, info in reg["crystals"].items():
        cif_p = gs_dir / info["cif_rel"]
        assert cif_p.is_file(), f"Missing golden sentinel CIF for {key}: {cif_p}"


def test_multi_configuration_branch_summary():
    summary = BaseHTSEvaluator.build_configuration_summary(
        [
            {"label": "FM_z", "energy_eV": -24.510, "magnetic_moment_uB": 3.0},
            {"label": "FM_x", "energy_eV": -24.508, "magnetic_moment_uB": 3.0},
            {"label": "AFM_z", "energy_eV": -24.480, "magnetic_moment_uB": 0.0},
        ],
        reference_label="FM_z",
    )
    assert summary["n_configurations"] == 3
    assert summary["ground_state_label"] == "FM_z"
    assert math.isclose(summary["energy_spread_meV"], 30.0, abs_tol=1e-3)
    afm = [b for b in summary["branches"] if b["label"] == "AFM_z"][0]
    assert math.isclose(afm["delta_E_from_ref_meV"], 30.0, abs_tol=1e-3)


def test_g9_polar_branch_and_g10_e_hull_qa_gates():
    recipe = {
        "metadata": {"name": "test_polar_hull"},
        "funnel": {"target_metric": "spontaneous_polarization_uC_cm2", "positive_threshold": 5.0},
        "qa_gates": {
            "require_all_converged": True,
            "min_dmin_ratio": 0.80,
            "max_strain_pct": 12.0,
            "polar_branch_gate": {
                "enabled": True,
                "min_path_gap_eV": 0.01,
                "require_same_branch_continuous": True,
                "max_branch_jump_uC_cm2": 30.0,
            },
            "max_e_hull_meV_atom": 50.0,
        },
    }
    good_rows = [
        {
            "material_id": "m1",
            "formula": "BaTiO3",
            "status": "OK",
            "tier2_ran": True,
            "all_converged": True,
            "label": "positive",
            "spontaneous_polarization_uC_cm2": 45.9,
            "min_dmin_ratio": 0.96,
            "max_strain_pct": 2.1,
            "path_min_gap_eV": 1.65,
            "same_branch_continuous": True,
            "branch_max_jump_uC_cm2": 5.1,
            "e_hull_meV_atom": 0.0,
        },
        # Metallic path cleanly intercepted at Tier-1 -> should NOT fail G9, only logged as notice!
        {
            "material_id": "m2",
            "formula": "BiFeO3",
            "status": "OK",
            "tier2_ran": False,
            "tier1_converged": True,
            "all_converged": True,
            "label": "filtered_tier1",
            "min_dmin_ratio": 0.92,
            "max_strain_pct": 5.0,
            "path_min_gap_eV": 0.0,
        },
    ]
    rep_ok = evaluate_universal_qa(good_rows, recipe)
    assert rep_ok["overall"] == "PASS"
    assert rep_ok["gates"]["G9_POLAR_BRANCH_CONTINUITY"]["status"] == "PASS"
    assert rep_ok["gates"]["G10_THERMODYNAMIC_STABILITY"]["status"] == "PASS"
    assert rep_ok["scientific_audit_notices"]["TIER1_REJECTED_SAFETY"]["count"] == 1

    # Leaked metallic path & high E_hull into Tier-2 MUST FAIL both G9 and G10
    bad_rows = [
        {
            "material_id": "m_bad",
            "formula": "BadOxide",
            "status": "OK",
            "tier2_ran": True,
            "all_converged": True,
            "label": "positive",
            "spontaneous_polarization_uC_cm2": 40.0,
            "min_dmin_ratio": 0.95,
            "max_strain_pct": 3.0,
            "path_min_gap_eV": 0.0,
            "same_branch_continuous": False,
            "branch_max_jump_uC_cm2": 50.0,
            "e_hull_meV_atom": 120.0,
        }
    ]
    rep_bad = evaluate_universal_qa(bad_rows, recipe)
    assert rep_bad["overall"] == "FAIL"
    assert rep_bad["gates"]["G9_POLAR_BRANCH_CONTINUITY"]["status"] == "FAIL"
    assert rep_bad["gates"]["G10_THERMODYNAMIC_STABILITY"]["status"] == "FAIL"


def test_pymatgen_e_hull_computation_and_cli(tmp_path: Path):
    pytest.importorskip("pymatgen")
    refs = [
        {"material_id": "ref-A", "formula": "Mg", "energy_per_atom_eV": -1.50},
        {"material_id": "ref-O", "formula": "O", "energy_per_atom_eV": -4.90},
        {"material_id": "ref-MgO", "formula": "MgO", "energy_per_atom_eV": -6.00},
    ]
    cands = [
        {"material_id": "cand-gs", "formula": "MgO", "energy_per_atom_eV": -6.00},
        {"material_id": "cand-meta", "formula": "MgO", "energy_per_atom_eV": -5.92},
        {"material_id": "cand-miss", "formula": "LiF", "energy_per_atom_eV": -5.00},
    ]
    out = compute_e_hull_entries(cands, refs)
    by_id = {r["material_id"]: r for r in out}
    assert by_id["cand-gs"]["e_hull_status"] == "OK"
    assert math.isclose(by_id["cand-gs"]["e_hull_meV_atom"], 0.0, abs_tol=1e-3)
    assert math.isclose(by_id["cand-meta"]["e_hull_meV_atom"], 80.0, abs_tol=1e-2)
    assert by_id["cand-miss"]["e_hull_status"] == "MISSING_ELEMENTAL_REFERENCES"

    ref_json = tmp_path / "refs.json"
    ref_json.write_text(json.dumps(refs), encoding="utf-8")
    cand_csv = tmp_path / "cands.csv"
    with cand_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["material_id", "formula", "energy_per_atom_eV"])
        w.writeheader()
        w.writerows(cands[:2])
    out_csv = tmp_path / "hull_out.csv"
    summary = run_hull_cli(candidates_csv=cand_csv, references_path=ref_json, out_csv=out_csv)
    assert summary["n_evaluated"] == 2
    assert summary["n_stable_le_50meV"] == 1
    assert out_csv.is_file()


def test_descriptor_cv_exports_feature_attributions(tmp_path: Path):
    rows = [
        {"material_id": "a1", "formula": "AgCl", "chemsys": "Ag-Cl", "label": "positive", "f1": 3.0, "f2": 1.0},
        {"material_id": "a2", "formula": "PbTe", "chemsys": "Pb-Te", "label": "positive", "f1": 3.4, "f2": 1.2},
        {"material_id": "a3", "formula": "SnSe", "chemsys": "Se-Sn", "label": "positive", "f1": 3.2, "f2": 0.9},
        {"material_id": "b1", "formula": "Si", "chemsys": "Si", "label": "negative", "f1": 0.5, "f2": 4.0},
        {"material_id": "b2", "formula": "MgO", "chemsys": "Mg-O", "label": "negative", "f1": 0.6, "f2": 3.8},
        {"material_id": "b3", "formula": "AlN", "chemsys": "Al-N", "label": "negative", "f1": 0.4, "f2": 4.2},
    ]
    rcsv = tmp_path / "res.csv"
    with rcsv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    summary = run_project_descriptor_audit(
        results_csv=rcsv,
        out_dir=tmp_path / "desc",
        feature_cols=["f1", "f2"],
    )
    assert summary["attribution_backend"] in {"shap.LinearExplainer", "permutation_plus_linear_fallback"}
    assert len(summary["feature_attributions"]) == 2
    assert (tmp_path / "desc" / "feature_attributions.csv").is_file()
