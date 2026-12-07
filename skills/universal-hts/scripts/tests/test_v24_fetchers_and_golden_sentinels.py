"""Regression tests for v2.4.0: unified Stage -1 fetchers (OPTIMADE/MP/JARVIS) & 6-domain offline golden sentinels."""
from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from ase.io import read

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
GOLDEN_DIR = SCRIPTS_DIR.parent / "references" / "golden_sentinels"
INGEST_SCRIPT = SCRIPTS_DIR / "ingest_recipe.py"
RUN_HTS = SCRIPTS_DIR / "run_hts.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.structure_fetchers import (
    OPTIMADE_PROVIDERS,
    build_optimade_filter,
    fetch_jarvis,
    fetch_optimade,
    optimade_entry_to_atoms,
)

SAMPLE_OPTIMADE_PAYLOAD = {
    "data": [
        {
            "id": "mp-149",
            "type": "structures",
            "attributes": {
                "chemical_formula_reduced": "Si",
                "dimension_types": [1, 1, 1],
                "lattice_vectors": [
                    [0.0, 2.715, 2.715],
                    [2.715, 0.0, 2.715],
                    [2.715, 2.715, 0.0],
                ],
                "cartesian_site_positions": [
                    [0.0, 0.0, 0.0],
                    [1.3575, 1.3575, 1.3575],
                ],
                "species_at_sites": ["Si1", "Si1"],
                "species": [{"name": "Si1", "chemical_symbols": ["Si"], "concentration": [1.0]}],
            },
        },
        {
            "id": "mp-disordered",
            "type": "structures",
            "attributes": {
                "chemical_formula_reduced": "FeNi",
                "dimension_types": [1, 1, 1],
                "lattice_vectors": [[3.0, 0, 0], [0, 3.0, 0], [0, 0, 3.0]],
                "cartesian_site_positions": [[0.0, 0.0, 0.0]],
                "species_at_sites": ["FeNi"],
                "species": [{"name": "FeNi", "chemical_symbols": ["Fe", "Ni"], "concentration": [0.5, 0.5]}],
            },
        },
    ],
    "links": {"next": None},
}


class _FakeHTTPResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def test_optimade_filter_builder_and_atoms_conversion():
    filt = build_optimade_filter(elements=["Li", "P", "S"], max_nsites=32)
    assert 'elements HAS ALL "Li","P","S"' in filt
    assert "nsites <= 32" in filt

    atoms = optimade_entry_to_atoms(SAMPLE_OPTIMADE_PAYLOAD["data"][0])
    assert len(atoms) == 2
    assert atoms.get_chemical_symbols() == ["Si", "Si"]
    assert all(atoms.pbc)

    # Disordered partial occupancy entry must raise cleanly
    with pytest.raises(ValueError, match="disordered"):
        optimade_entry_to_atoms(SAMPLE_OPTIMADE_PAYLOAD["data"][1])


def test_fetch_optimade_and_jarvis_fallback_offline_mock(monkeypatch, tmp_path):
    assert {"mp", "oqmd", "cod", "aflow", "mcloud", "jarvis"}.issubset(OPTIMADE_PROVIDERS.keys())

    captured_urls: list[str] = []

    def _fake_urlopen(req, timeout=25):
        captured_urls.append(req.full_url)
        return _FakeHTTPResp(json.dumps(SAMPLE_OPTIMADE_PAYLOAD).encode("utf-8"))

    monkeypatch.setattr("lib.structure_fetchers.urllib.request.urlopen", _fake_urlopen)

    out_opt = tmp_path / "opt_pool"
    rows = fetch_optimade(out_opt, provider="oqmd", elements=["Si"], max_nsites=8, limit=5)
    assert len(rows) == 1  # disordered entry skipped cleanly
    assert rows[0]["material_id"] == "mp-149"
    assert rows[0]["source"] == "OPTIMADE:oqmd"
    assert rows[0]["cif_path"] == "cifs/mp-149_Si.cif"
    assert (out_opt / rows[0]["cif_path"]).is_file()
    assert len(read(str(out_opt / rows[0]["cif_path"]))) == 2
    assert "oqmd.org/optimade/v1/structures" in captured_urls[0]

    # When jarvis-tools is absent, fetch_jarvis transparently falls back to JARVIS OPTIMADE v1
    monkeypatch.setitem(sys.modules, "jarvis", None)
    monkeypatch.setitem(sys.modules, "jarvis.db.figshare", None)
    out_jv = tmp_path / "jarvis_pool"
    jrows = fetch_jarvis(out_jv, elements=["Si"], limit=3)
    assert len(jrows) == 1
    assert jrows[0]["source"] == "OPTIMADE:jarvis"
    assert "jarvis.nist.gov/optimade/jarvisdft/v1/structures" in captured_urls[-1]


def test_all_6_domain_golden_sentinel_suites_exist_and_load_offline():
    reg = json.loads((GOLDEN_DIR / "registry.json").read_text(encoding="utf-8"))
    expected_domains = {
        "finite_temp_bandgap",
        "thermoelectric_zt",
        "solid_electrolyte",
        "ferroelectric_polar",
        "2d_magnetism",
        "catalysis_adsorption",
    }
    assert expected_domains.issubset(set(reg["suites"].keys()))

    for domain in sorted(expected_domains):
        suite_csv = GOLDEN_DIR / f"{domain}.csv"
        assert suite_csv.is_file()
        rows = list(csv.DictReader(suite_csv.open(encoding="utf-8")))
        assert len(rows) >= 4
        assert any(r["expected_label"] == "positive" for r in rows)
        assert any(r["expected_label"] == "negative" for r in rows)
        for r in rows:
            cif_p = GOLDEN_DIR / r["cif_path"]
            assert cif_p.is_file(), f"Missing golden CIF for {domain}: {cif_p}"
            atoms = read(str(cif_p))
            assert len(atoms) >= 1
            float(r["reference_value"])  # must be numeric


def test_ingest_recipe_auto_populates_real_golden_sentinel_cifs(tmp_path):
    proj = tmp_path / "ferro_campaign"
    proc = subprocess.run(
        [
            sys.executable,
            str(INGEST_SCRIPT),
            "--recipe",
            str(RECIPES_DIR / "ferroelectric_polar.yaml"),
            "--out-dir",
            str(proj),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    sent_csv = proj / "sentinel" / "sentinel_pool.csv"
    rows = list(csv.DictReader(sent_csv.open(encoding="utf-8")))
    assert len(rows) == 5
    for r in rows:
        assert not r["cif_path"].startswith("REPLACE_WITH")
        cif_p = sent_csv.parent / r["cif_path"]
        assert cif_p.is_file()
        assert len(read(str(cif_p))) >= 2


def test_run_hts_fetch_cli_subcommand_help_and_mp_key_guard(tmp_path):
    help_proc = subprocess.run(
        [sys.executable, str(RUN_HTS), "fetch", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_proc.returncode == 0
    assert "optimade" in help_proc.stdout and "jarvis" in help_proc.stdout

    guard_proc = subprocess.run(
        [
            sys.executable,
            str(RUN_HTS),
            "fetch",
            "--source",
            "mp",
            "--ids",
            "mp-149",
            "--api-key-env",
            "UNSET_UHTS_MP_KEY_V24",
            "--out-dir",
            str(tmp_path / "mp_out"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert guard_proc.returncode == 1
    assert "UNSET_UHTS_MP_KEY_V24" in guard_proc.stderr
