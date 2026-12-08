"""Regression tests for v2.8 automatic screening_report.md and 3-panel Fig_screening_overview."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from ase.build import bulk
from ase.io import write

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
RUN_HTS = SCRIPTS_DIR / "run_hts.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.prl_plotting import classify_cohort_groups, render_screening_overview_figure
from lib.recipe_loader import load_recipe
from lib.screening_report import build_screening_report


def test_single_shard_funnel_auto_generates_report_and_overview(tmp_path):
    """Running single-shard `run_hts.py funnel` auto-generates qa/screening_report.md + 3-panel overview figure."""
    recipe_p = RECIPES_DIR / "finite_temp_bandgap.yaml"
    raw_dir = tmp_path / "raw_cifs"
    raw_dir.mkdir()
    write(str(raw_dir / "mp-1_Si.cif"), bulk("Si", "diamond", a=5.43))
    write(str(raw_dir / "mp-2_MgO.cif"), bulk("MgO", "rocksalt", a=4.21))
    write(str(raw_dir / "mp-3_AlN.cif"), bulk("AlN", "wurtzite", a=3.11, c=4.98))

    clean_csv = tmp_path / "pool" / "clean_pool.csv"
    dropped_csv = tmp_path / "pool" / "dropped.csv"
    p0 = subprocess.run(
        [sys.executable, str(RUN_HTS), "pool", "--recipe", str(recipe_p), "--input-dir", str(raw_dir), "--out", str(clean_csv), "--dropped-out", str(dropped_csv)],
        text=True, capture_output=True,
    )
    assert p0.returncode == 0, p0.stderr

    funnel_dir = tmp_path / "funnel"
    pf = subprocess.run(
        [
            sys.executable, str(RUN_HTS), "funnel",
            "--recipe", str(recipe_p),
            "--pool", str(clean_csv),
            "--evaluator", "builtin_demo",
            "--allow-demo",
            "--skip-sentinel-gate",
            "--out-dir", str(funnel_dir),
        ],
        text=True, capture_output=True,
    )
    assert pf.returncode == 0, pf.stderr

    # Verify automatic post-screening report & 3-panel overview figure
    rep_md = tmp_path / "qa" / "screening_report.md"
    assert rep_md.is_file(), "Expected qa/screening_report.md to be auto-generated after single-shard funnel"
    txt = rep_md.read_text(encoding="utf-8")
    for sec in (
        "## 1. 筛选目标",
        "## 2. 筛选流程与方案设计",
        "## 3. 数据库选材与总材料池构成（含经典对照材料）",
        "## 4. 本地可用工具与预训练模型检索",
        "## 5. 筛选工具制作、工具来源溯源与经典对照校准",
        "## 6. 筛选执行与多维度结果分析",
        "## 7. 筛选结果三联汇总图与复核建议",
        "Fig_screening_overview.png",
        "工具来源与出处",
        "Step 3 数据库选材与建总池",
        "Step 4 本地工具与模型检索",
    ):
        assert sec in txt, f"Missing required report section/token: {sec}"

    for ext, sub in (("png", "PNG_600dpi"), ("pdf", "PDF_vector"), ("svg", "SVG_vector")):
        fig_p = tmp_path / "figures" / sub / f"Fig_screening_overview.{ext}"
        assert fig_p.is_file() and fig_p.stat().st_size > 1000, f"Missing/empty overview figure: {fig_p}"


def test_report_and_plot_cross_domain_crystal_system_fallback(tmp_path):
    """Non-catalysis recipe uses crystal-system classification and passes both `plot` and `report` CLI."""
    recipe_p = RECIPES_DIR / "thermoelectric_zt.yaml"
    (tmp_path / "recipe.yaml").write_text(recipe_p.read_text(encoding="utf-8"), encoding="utf-8")

    # Create 4 CIFs across 3 crystal systems (Cubic, Hexagonal, Tetragonal-like)
    raw_dir = tmp_path / "raw_cifs"
    raw_dir.mkdir()
    write(str(raw_dir / "mp-10_Si.cif"), bulk("Si", "diamond", a=5.43))
    write(str(raw_dir / "mp-11_MgO.cif"), bulk("MgO", "rocksalt", a=4.21))
    write(str(raw_dir / "mp-12_ZnO.cif"), bulk("ZnO", "wurtzite", a=3.25, c=5.20))
    write(str(raw_dir / "mp-13_Sn.cif"), bulk("Sn", "diamond", a=6.49))

    (tmp_path / "funnel").mkdir()
    (tmp_path / "qa").mkdir()
    (tmp_path / "sentinel").mkdir()
    (tmp_path / "descriptors").mkdir()

    rows = [
        {"material_id": "mp-10", "formula": "Si", "chemsys": "Si", "sg_number": "227", "sg_symbol": "Fd-3m", "status": "OK", "all_converged": "True", "tier1_score": "1.2", "tier2_ran": "True", "kappa_l_W_mK": "1.1", "target_value": "1.1", "label": "positive", "max_strain_pct": "1.2", "min_dmin_ratio": "0.98", "cif_path": str(raw_dir / "mp-10_Si.cif")},
        {"material_id": "mp-11", "formula": "MgO", "chemsys": "Mg-O", "sg_number": "225", "sg_symbol": "Fm-3m", "status": "OK", "all_converged": "True", "tier1_score": "14.5", "tier2_ran": "False", "kappa_l_W_mK": "", "target_value": "", "label": "filtered_tier1", "max_strain_pct": "0.9", "min_dmin_ratio": "0.99", "cif_path": str(raw_dir / "mp-11_MgO.cif")},
        {"material_id": "mp-12", "formula": "ZnO", "chemsys": "O-Zn", "sg_number": "186", "sg_symbol": "P6_3mc", "status": "OK", "all_converged": "True", "tier1_score": "1.8", "tier2_ran": "True", "kappa_l_W_mK": "1.5", "target_value": "1.5", "label": "positive", "max_strain_pct": "2.1", "min_dmin_ratio": "0.96", "cif_path": str(raw_dir / "mp-12_ZnO.cif")},
        {"material_id": "mp-13", "formula": "Sn", "chemsys": "Sn", "sg_number": "141", "sg_symbol": "I4_1/amd", "status": "OK", "all_converged": "True", "tier1_score": "3.1", "tier2_ran": "True", "kappa_l_W_mK": "3.8", "target_value": "3.8", "label": "negative", "max_strain_pct": "3.5", "min_dmin_ratio": "0.94", "cif_path": str(raw_dir / "mp-13_Sn.cif")},
    ]
    with (tmp_path / "funnel" / "funnel_master.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    (tmp_path / "sentinel" / "sentinel_scoreboard.json").write_text(
        json.dumps({"calibration_passed": True, "recall": 1.0, "specificity": 1.0, "proxy_vs_dft_mae": 0.25, "proxy_vs_dft_spearman_rho": 0.95, "projected_walltime_hours": 0.5}),
        encoding="utf-8",
    )
    (tmp_path / "qa" / "universal_qa_report.json").write_text(
        json.dumps({"overall": "PASS", "n_materials": 4, "n_tier2_evaluated": 3, "n_tier1_filtered": 1, "gates": {"G0_NONEMPTY_TIER2": {"status": "PASS", "n_failed": 0}, "G1_CONVERGENCE": {"status": "PASS", "n_failed": 0}}}),
        encoding="utf-8",
    )
    (tmp_path / "descriptors" / "descriptor_audit_summary.json").write_text(
        json.dumps({"n_samples": 3, "n_unique_groups": 3, "group_col": "chemsys", "zero_group_leakage_verified": True, "models": {"nested_linear_group_cv": {"roc_auc": 0.85, "pr_auc_ap": 0.90}, "nested_gbdt_group_cv": {"roc_auc": 0.88, "pr_auc_ap": 0.92}}}),
        encoding="utf-8",
    )

    # Test `run_hts.py plot` renders BOTH Fig1_hts_summary and Fig_screening_overview
    pp = subprocess.run([sys.executable, str(RUN_HTS), "plot", "--project", str(tmp_path)], text=True, capture_output=True)
    assert pp.returncode == 0, pp.stderr
    assert (tmp_path / "figures" / "PNG_600dpi" / "Fig1_hts_summary.png").is_file()
    assert (tmp_path / "figures" / "PNG_600dpi" / "Fig_screening_overview.png").is_file()

    # Test `run_hts.py report` renders screening_report.md + audit_log.md + dashboard.html
    pr = subprocess.run([sys.executable, str(RUN_HTS), "report", "--project", str(tmp_path), "--export-dashboard"], text=True, capture_output=True)
    assert pr.returncode == 0, pr.stderr
    rep_txt = (tmp_path / "qa" / "screening_report.md").read_text(encoding="utf-8")
    assert "Crystal system classification" in rep_txt
    assert "三阶非谐力常数" in rep_txt  # domain-specific thermoelectric verification recommendation
    assert "0.88" in rep_txt
    assert "## 5. 筛选工具制作、工具来源溯源与经典对照校准" in rep_txt
    assert "universal-hts v2.9.0" in rep_txt
    assert (tmp_path / "qa" / "dashboard.html").is_file()


def test_catalysis_chemical_family_and_signed_dg_overview(tmp_path):
    """Catalysis metallic alloy cohorts automatically select chemical-family grouping and signed dG_H* axis."""
    recipe = load_recipe(RECIPES_DIR / "catalysis_adsorption.yaml")
    raw_dir = tmp_path / "raw_cifs"
    raw_dir.mkdir()
    for mid, el in (("mp-1", "Pt"), ("mp-2", "Ni"), ("mp-3", "Au"), ("mp-4", "Cu")):
        write(str(raw_dir / f"{mid}_{el}.cif"), bulk(el, "fcc", a=3.9))

    # Provide a synthetic evaluator.py importing mattersim & ase to verify provenance auto-detection
    (tmp_path / "evaluator.py").write_text("import mattersim\nfrom ase import Atoms\n", encoding="utf-8")

    rows = [
        {"material_id": "mp-1", "formula": "Pt", "chemsys": "Pt", "sg_number": "225", "sg_symbol": "Fm-3m", "status": "OK", "tier2_ran": "True", "tier1_score": "0.08", "abs_delta_G_opt_eV": "0.09", "dG_H_signed_eV": "-0.09", "min_MH_dist_A": "1.78", "best_site": "hollow", "label": "positive", "cif_path": str(raw_dir / "mp-1_Pt.cif")},
        {"material_id": "mp-2", "formula": "Ni", "chemsys": "Ni", "sg_number": "225", "sg_symbol": "Fm-3m", "status": "OK", "tier2_ran": "True", "tier1_score": "0.11", "abs_delta_G_opt_eV": "0.10", "dG_H_signed_eV": "-0.10", "min_MH_dist_A": "1.70", "best_site": "hollow", "label": "positive", "cif_path": str(raw_dir / "mp-2_Ni.cif")},
        {"material_id": "mp-3", "formula": "Au", "chemsys": "Au", "sg_number": "225", "sg_symbol": "Fm-3m", "status": "OK", "tier2_ran": "True", "tier1_score": "0.52", "abs_delta_G_opt_eV": "0.46", "dG_H_signed_eV": "+0.46", "min_MH_dist_A": "1.95", "best_site": "ontop", "label": "negative", "cif_path": str(raw_dir / "mp-3_Au.cif")},
        {"material_id": "mp-4", "formula": "Cu", "chemsys": "Cu", "sg_number": "225", "sg_symbol": "Fm-3m", "status": "OK", "tier2_ran": "False", "tier1_score": "0.38", "abs_delta_G_opt_eV": "", "dG_H_signed_t1_eV": "+0.38", "min_MH_dist_A": "1.82", "label": "filtered_tier1", "cif_path": str(raw_dir / "mp-4_Cu.cif")},
    ]
    (tmp_path / "funnel").mkdir()
    all_fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
    with (tmp_path / "funnel" / "funnel_master.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=all_fields, restval="")
        w.writeheader()
        w.writerows(rows)

    x_lbl, groups, idxs = classify_cohort_groups(rows, recipe)
    assert x_lbl == "Chemical family classification"
    assert len(groups) == 3 and set(idxs) == {0, 1, 2}

    res = render_screening_overview_figure(tmp_path, recipe, stem="Fig_her_overview")
    assert res["qa"]["passed"] is True
    assert res["meta"]["x_col"] == "dG_H_signed_eV"
    assert res["meta"]["y_col"] == "min_MH_dist_A"
    assert res["meta"]["n_crystal_insets"] >= 2

    md = build_screening_report(tmp_path, recipe, rows, overview_fig_relpath="../figures/PNG_600dpi/Fig_her_overview.png")
    assert "自旋极化与泛函敏感性复核" in md
    assert "最优吸附位点分布" in md
    assert "经典对照" in md and "离线标准基准库" in md
    assert "哨兵" not in md
    assert "MatterSim MLIP" in md
    assert "Microsoft Research" in md

    p_help = subprocess.run([sys.executable, str(RUN_HTS), "benchmark", "--help"], text=True, capture_output=True)
    assert p_help.returncode == 0 and "--benchmark-csv" in p_help.stdout
