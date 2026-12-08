"""End-to-end tests for v2.9 streamlined 7-step workflow:
  - Step 3: unified pool merging classic references (`--references-csv`) without duplicating existing crystals
  - Step 4: local tools + pre-trained model weights discovery (`run_hts.py tools --scan-dir`)
  - Step 5+6: in-pool `is_reference=True` priority calibration (`--calibrate-first`) + checkpoint reuse + auto QA
  - Step 7: 3-panel overview figure + 7-section screening_report.md containing discovered models & `[经典对照]` tags
"""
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


def test_v29_streamlined_7step_e2e_with_local_models_and_inpool_calibration(tmp_path):
    # Prepare recipe & local project folder
    recipe_p = RECIPES_DIR / "catalysis_adsorption.yaml"
    (tmp_path / "recipe.yaml").write_text(recipe_p.read_text(encoding="utf-8"), encoding="utf-8")

    # Step 3: Raw pool has Pt, Ni, Au (Pt & Au will overlap with references; Ag is extra reference)
    raw_dir = tmp_path / "raw_cifs"
    raw_dir.mkdir()
    write(str(raw_dir / "mp-126_Pt.cif"), bulk("Pt", "fcc", a=3.92))
    write(str(raw_dir / "mp-23_Ni.cif"), bulk("Ni", "fcc", a=3.52))
    write(str(raw_dir / "mp-81_Au.cif"), bulk("Au", "fcc", a=4.08))

    ref_dir = tmp_path / "refs"
    ref_dir.mkdir()
    write(str(ref_dir / "ref_Pt.cif"), bulk("Pt", "fcc", a=3.92))
    write(str(ref_dir / "ref_Ag.cif"), bulk("Ag", "fcc", a=4.09))
    ref_csv = ref_dir / "references.csv"
    with ref_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["material_id", "formula", "cif_path", "expected_label", "reference_value"])
        w.writeheader()
        w.writerow({"material_id": "ref_Pt", "formula": "Pt", "cif_path": "ref_Pt.cif", "expected_label": "positive", "reference_value": "0.09"})
        w.writerow({"material_id": "ref_Ag", "formula": "Ag", "cif_path": "ref_Ag.cif", "expected_label": "negative", "reference_value": "0.55"})

    clean_csv = tmp_path / "pool" / "clean_pool.csv"
    p_pool = subprocess.run(
        [
            sys.executable, str(RUN_HTS), "pool",
            "--recipe", str(tmp_path / "recipe.yaml"),
            "--input-dir", str(raw_dir),
            "--references-csv", str(ref_csv),
            "--out", str(clean_csv),
        ],
        text=True, capture_output=True,
    )
    assert p_pool.returncode == 0, p_pool.stderr
    pool_rows = list(csv.DictReader(clean_csv.open(encoding="utf-8")))
    # Pt was already in raw_dir -> tagged in-place (not duplicated!); Ag was merged -> total 4 unique crystals, 2 refs
    assert len(pool_rows) == 4
    refs_in_pool = [r for r in pool_rows if r["is_reference"] == "True"]
    assert len(refs_in_pool) == 2
    assert {r["formula"] for r in refs_in_pool} == {"Pt", "Ag"}

    # Step 4: Create a synthetic local trained model file and verify `run_hts.py tools` discovers it
    models_dir = tmp_path / "local_models"
    models_dir.mkdir()
    fake_ckpt = models_dir / "custom_mattersim_her_v1.pth"
    fake_ckpt.write_bytes(b"0" * 32768)  # 32 KB synthetic checkpoint

    p_tools = subprocess.run(
        [
            sys.executable, str(RUN_HTS), "tools",
            "--project", str(tmp_path),
            "--scan-dir", str(models_dir),
        ],
        text=True, capture_output=True,
    )
    assert p_tools.returncode == 0, p_tools.stderr
    inv_p = tmp_path / "local_tools_inventory.json"
    assert inv_p.is_file()
    inv = json.loads(inv_p.read_text(encoding="utf-8"))
    model_names = [m["name"] for m in inv["pretrained_models"]]
    assert "custom_mattersim_her_v1.pth" in model_names

    # Step 5: Write a minimal deterministic evaluator declaring exact SUPPORTED_METRICS
    eval_py = tmp_path / "evaluator.py"
    eval_py.write_text(
        """from pathlib import Path
from lib.evaluator_base import BaseHTSEvaluator

class SimpleTestHEREvaluator(BaseHTSEvaluator):
    SUPPORTED_METRICS = {"abs_delta_G_opt_eV"}
    VERSION = "1.0.0-test"

    _VALS = {"Pt": -0.09, "Ni": -0.11, "Au": 0.46, "Ag": 0.55}

    def tier1_evaluate(self, atoms, row, work_dir):
        f = row.get("formula", "")
        dg = self._VALS.get(f, 0.30)
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": abs(dg),
            "pass_tier1": abs(dg) <= 0.35,
            "min_dmin_ratio": 0.96,
            "max_strain_pct": 1.2,
            "dG_H_signed_t1_eV": dg,
            "min_MH_dist_A": 1.75 if abs(dg) < 0.2 else 1.95,
        }

    def tier2_evaluate(self, atoms, row, tier1_result, work_dir):
        f = row.get("formula", "")
        dg = self._VALS.get(f, 0.30)
        return {
            "status": "OK",
            "converged": True,
            "target_value": abs(dg),
            "abs_delta_G_opt_eV": abs(dg),
            "label": "positive" if abs(dg) < 0.15 else "negative",
            "min_dmin_ratio": 0.96,
            "max_strain_pct": 1.2,
            "dG_H_signed_eV": dg,
            "min_MH_dist_A": 1.72 if abs(dg) < 0.2 else 1.96,
            "best_site": "hollow" if abs(dg) < 0.2 else "ontop",
        }
""",
        encoding="utf-8",
    )

    # Step 6: Single command `funnel --calibrate-first` -> calibrates on in-pool Pt/Ag -> runs rest -> auto QA -> auto report+overview!
    p_fun = subprocess.run(
        [
            sys.executable, str(RUN_HTS), "funnel",
            "--recipe", str(tmp_path / "recipe.yaml"),
            "--pool", str(clean_csv),
            "--evaluator", str(eval_py),
            "--out-dir", str(tmp_path / "funnel"),
            "--calibrate-first",
        ],
        text=True, capture_output=True,
    )
    assert p_fun.returncode == 0, f"STDERR:\n{p_fun.stderr}\nSTDOUT:\n{p_fun.stdout}"

    # Verify calibration scoreboard, auto QA report, 3-panel overview figure, and 7-step screening_report.md
    sb = json.loads((tmp_path / "sentinel" / "sentinel_scoreboard.json").read_text(encoding="utf-8"))
    assert sb["calibration_passed"] is True and sb["recall"] == 1.0 and sb["specificity"] == 1.0

    qa = json.loads((tmp_path / "qa" / "universal_qa_report.json").read_text(encoding="utf-8"))
    assert qa["overall"] == "PASS"

    rep_txt = (tmp_path / "qa" / "screening_report.md").read_text(encoding="utf-8")
    assert "custom_mattersim_her_v1.pth" in rep_txt
    assert "`[经典对照]`" in rep_txt
    assert "Fig_screening_overview.png" in rep_txt
    assert "哨兵" not in rep_txt
    assert (tmp_path / "figures" / "PNG_600dpi" / "Fig_screening_overview.png").is_file()
