"""Regression tests for polymorph discovery, audit_log.md, live HTTP dashboard API, offline HTML, and release zip."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import threading
import urllib.request
import zipfile
from http.server import HTTPServer
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SCRIPTS_DIR.parent.parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
RUN_HTS = SCRIPTS_DIR / "run_hts.py"
PKG_RELEASE = REPO_ROOT / "scripts" / "package_release.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from dashboard import make_handler
from lib.audit_report import discover_polymorph_switches


def test_polymorph_switch_discovery_report_and_dashboard_live_and_offline(tmp_path):
    pdir = tmp_path / "demo_campaign"
    for sub in ("pool", "sentinel", "funnel", "qa"):
        (pdir / sub).mkdir(parents=True)

    # Copy recipe
    recipe_src = RECIPES_DIR / "finite_temp_bandgap.yaml"
    (pdir / "recipe.yaml").write_text(recipe_src.read_text(encoding="utf-8"), encoding="utf-8")

    # Write clean pool + funnel master with a BaO polymorph switch (Fm-3m positive vs P6_3/mmc negative)
    rows = [
        {
            "material_id": "mp-1", "formula": "BaO", "chemsys": "Ba-O", "sg_symbol": "Fm-3m",
            "status": "OK", "all_converged": "True", "tier1_score": "135.0",
            "target_value": "142.4", "dEg_100_500_meV": "142.4", "label": "positive",
            "min_dmin_ratio": "0.94", "max_strain_pct": "1.8",
        },
        {
            "material_id": "mp-2", "formula": "BaO", "chemsys": "Ba-O", "sg_symbol": "P6_3/mmc",
            "status": "OK", "all_converged": "True", "tier1_score": "-150.0",
            "target_value": "-160.3", "dEg_100_500_meV": "-160.3", "label": "negative",
            "min_dmin_ratio": "0.93", "max_strain_pct": "2.1",
        },
        {
            "material_id": "mp-3", "formula": "Si", "chemsys": "Si", "sg_symbol": "Fd-3m",
            "status": "OK", "all_converged": "True", "tier1_score": "-10.0",
            "target_value": "-12.0", "dEg_100_500_meV": "-12.0", "label": "negative",
            "min_dmin_ratio": "0.95", "max_strain_pct": "0.5",
        },
    ]
    master_csv = pdir / "funnel" / "funnel_master.csv"
    with master_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    (pdir / "pool" / "clean_pool.csv").write_text(master_csv.read_text(encoding="utf-8"), encoding="utf-8")

    switches = discover_polymorph_switches(rows, "dEg_100_500_meV")
    assert len(switches) == 1 and switches[0]["formula"] == "BaO"

    # Run Stage 3 QA + Stage 4-6 report + offline HTML export
    p_qa = subprocess.run(
        [sys.executable, str(RUN_HTS), "qa", "--recipe", str(pdir / "recipe.yaml"), "--results-csv", str(master_csv), "--out-dir", str(pdir / "qa")],
        text=True, capture_output=True,
    )
    assert p_qa.returncode == 0

    p_rep = subprocess.run(
        [sys.executable, str(RUN_HTS), "report", "--project", str(pdir), "--export-dashboard"],
        text=True, capture_output=True,
    )
    assert p_rep.returncode == 0
    assert (pdir / "qa" / "audit_log.md").is_file()
    assert (pdir / "qa" / "audit_summary.json").is_file()
    dash_html = pdir / "qa" / "dashboard.html"
    assert dash_html.is_file()
    html_txt = dash_html.read_text(encoding="utf-8")
    assert "BaO" in html_txt and "P6_3/mmc" in html_txt

    # Spin up live HTTP dashboard on ephemeral port 0 and verify / and /api/state
    server = HTTPServer(("127.0.0.1", 0), make_handler(pdir))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            assert resp.status == 200
            assert b"Universal HTS" in resp.read()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as resp:
            assert resp.status == 200
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["qa"]["overall"] == "PASS"
            assert len(payload["audit"]["polymorph_switches"]) == 1
            assert len(payload["rows"]) == 3
    finally:
        server.shutdown()
        server.server_close()


def test_release_packager_builds_clean_zip(tmp_path):
    p = subprocess.run([sys.executable, str(PKG_RELEASE), "--out-dir", str(tmp_path)], text=True, capture_output=True)
    assert p.returncode == 0
    zips = list(tmp_path.glob("universal-hts-*.zip"))
    assert len(zips) == 1
    with zipfile.ZipFile(zips[0], "r") as zf:
        names = zf.namelist()
        assert "universal-hts/SKILL.md" in names
        assert "universal-hts/manifest.json" in names
        assert "universal-hts/assets/dashboard/index.html" in names
        assert not any("__pycache__" in n for n in names)
