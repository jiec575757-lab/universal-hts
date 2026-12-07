"""End-to-end regression tests for the universal 7-stage HTS engine (pool -> sentinel -> funnel -> qa -> ingest)."""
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
INGEST_RECIPE = SCRIPTS_DIR / "ingest_recipe.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.sentinel_bench import compute_sentinel_scoreboard


def test_end_to_end_pool_funnel_and_hard_qa(tmp_path):
    recipe_p = RECIPES_DIR / "finite_temp_bandgap.yaml"

    # Build a tiny raw CIF pool: 2 valid semiconductors + 1 metallic alloy (should be dropped!)
    raw_dir = tmp_path / "raw_cifs"
    raw_dir.mkdir()
    write(str(raw_dir / "mp-1_Si.cif"), bulk("Si", "diamond", a=5.43))
    write(str(raw_dir / "mp-2_BaO.cif"), bulk("BaO", "rocksalt", a=5.54))
    write(str(raw_dir / "mp-3_CuAu.cif"), bulk("Cu", "fcc", a=3.61))  # metallic alloy -> dropped by finite_temp_bandgap

    clean_csv = tmp_path / "pool" / "clean_pool.csv"
    dropped_csv = tmp_path / "pool" / "dropped.csv"

    # Stage 0: Pool Hygiene
    p0 = subprocess.run(
        [sys.executable, str(RUN_HTS), "pool", "--recipe", str(recipe_p), "--input-dir", str(raw_dir), "--out", str(clean_csv), "--dropped-out", str(dropped_csv)],
        text=True, capture_output=True,
    )
    assert p0.returncode == 0
    kept_rows = list(csv.DictReader(clean_csv.open(encoding="utf-8")))
    dropped_rows = list(csv.DictReader(dropped_csv.open(encoding="utf-8")))
    assert len(kept_rows) == 2
    assert len(dropped_rows) == 1 and dropped_rows[0]["reason"] == "METALLIC_ALLOY"

    # Stage 2: Sharded Multi-Tier Funnel (run across 2 shards using builtin_demo evaluator + explicit merge)
    funnel_dir = tmp_path / "funnel"
    for sid in (1, 2):
        pf = subprocess.run(
            [
                sys.executable, str(RUN_HTS), "funnel",
                "--recipe", str(recipe_p),
                "--pool", str(clean_csv),
                "--evaluator", "builtin_demo",
                "--allow-demo",
                "--skip-sentinel-gate",
                "--out-dir", str(funnel_dir),
                "--shard-id", str(sid),
                "--num-shards", "2",
            ],
            text=True, capture_output=True,
        )
        assert pf.returncode == 0

    pm = subprocess.run(
        [sys.executable, str(RUN_HTS), "merge", "--out-dir", str(funnel_dir)],
        text=True, capture_output=True,
    )
    assert pm.returncode == 0

    master_csv = funnel_dir / "funnel_master.csv"
    master_rows = list(csv.DictReader(master_csv.open(encoding="utf-8")))
    assert len(master_rows) == 2

    # Stage 3: Hard Technical QA Gate -> MUST PASS (exit 0)
    qa_ok_dir = tmp_path / "qa_ok"
    p_qa_ok = subprocess.run(
        [sys.executable, str(RUN_HTS), "qa", "--recipe", str(recipe_p), "--results-csv", str(master_csv), "--out-dir", str(qa_ok_dir)],
        text=True, capture_output=True,
    )
    assert p_qa_ok.returncode == 0
    assert json.loads((qa_ok_dir / "universal_qa_report.json").read_text())["overall"] == "PASS"

    # Inject unconverged + out-of-bounds target value -> MUST FAIL (exit 1)!
    bad_csv = tmp_path / "bad_master.csv"
    bad_rows = [dict(master_rows[0])]
    bad_rows[0]["all_converged"] = "False"
    bad_rows[0]["dEg_100_500_meV"] = "9999.0"  # outside [-2000, 2000]
    with bad_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(bad_rows[0].keys()))
        w.writeheader()
        w.writerows(bad_rows)

    qa_bad_dir = tmp_path / "qa_bad"
    p_qa_bad = subprocess.run(
        [sys.executable, str(RUN_HTS), "qa", "--recipe", str(recipe_p), "--results-csv", str(bad_csv), "--out-dir", str(qa_bad_dir)],
        text=True, capture_output=True,
    )
    assert p_qa_bad.returncode == 1
    bad_rep = json.loads((qa_bad_dir / "universal_qa_report.json").read_text())
    assert bad_rep["gates"]["G1_CONVERGENCE"]["status"] == "FAIL"
    assert bad_rep["gates"]["G5_RECIPE_BOUNDS"]["status"] == "FAIL"


def test_ingest_recipe_generates_working_plugin_and_test(tmp_path):
    proj_dir = tmp_path / "te_campaign"
    p = subprocess.run(
        [sys.executable, str(INGEST_RECIPE), "--recipe", str(RECIPES_DIR / "thermoelectric_zt.yaml"), "--out-dir", str(proj_dir)],
        text=True, capture_output=True,
    )
    assert p.returncode == 0
    assert (proj_dir / "recipe.yaml").is_file()
    assert (proj_dir / "evaluator.py").is_file()
    assert (proj_dir / "study_brief.md").is_file()

    # Run the auto-generated pytest inside the scaffolded campaign!
    p_test = subprocess.run([sys.executable, "-m", "pytest", str(proj_dir / "test_evaluator.py"), "-q"], text=True, capture_output=True)
    assert p_test.returncode == 0


def test_sentinel_scoreboard_metrics():
    recipe = {"sentinels": {"min_recall": 0.75, "min_specificity": 0.90, "max_proxy_mae": 50.0}}
    recs = [
        {"expected_label": "positive", "pred_label": "positive", "tier1_score": 110.0, "target_value": 100.0, "elapsed_s": 10.0},
        {"expected_label": "positive", "pred_label": "positive", "tier1_score": 80.0, "target_value": 90.0, "elapsed_s": 12.0},
        {"expected_label": "negative", "pred_label": "negative", "tier1_score": -120.0, "target_value": -100.0, "elapsed_s": 8.0},
        {"expected_label": "negative", "pred_label": "negative", "tier1_score": -50.0, "target_value": -60.0, "elapsed_s": 10.0},
    ]
    sb = compute_sentinel_scoreboard(recs, recipe, total_pool_size=3600, parallel_workers=10)
    assert sb["calibration_passed"] is True
    assert sb["recall"] == 1.0
    assert sb["specificity"] == 1.0
    assert sb["proxy_vs_dft_mae"] == 12.5
    assert sb["projected_walltime_hours"] == 1.0
