"""Regression tests for built-in ASE/MLIP, VASP/QE I/O parsers, Slurm ops, and checkpoint resume."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ase.build import bulk
from ase.io import write

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.dft_io import parse_qe_scf_output, parse_vasp_output, write_qe_scf_input, write_vasp_inputs
from lib.evaluator_base import BaseHTSEvaluator, load_evaluator
from lib.funnel_runner import run_sharded_funnel
from lib.recipe_loader import load_recipe
from lib.slurm_ops import make_clean_subenv, render_slurm_array_script, summarize_checkpoint_progress


def test_ase_mlip_plugin_runs_real_emt_relaxation(tmp_path, monkeypatch):
    monkeypatch.setenv("UHTS_MLIP_BACKEND", "emt")
    monkeypatch.setenv("UHTS_RELAX_STEPS", "10")
    recipe = load_recipe(RECIPES_DIR / "_template.yaml")
    recipe["funnel"]["target_metric"] = "energy_per_atom_eV"
    recipe["funnel"]["target_unit"] = "eV/atom"
    ev = load_evaluator("ase_mlip", recipe)

    # Slightly strained fcc Cu -> real BFGS relaxation under EMT
    cu = bulk("Cu", "fcc", a=3.68)
    t1 = ev.tier1_evaluate(cu, {"material_id": "cu-1", "formula": "Cu"}, tmp_path / "t1")
    assert t1["status"] == "OK"
    assert t1["min_dmin_ratio"] > 0.90
    assert t1["max_strain_pct"] < 10.0

    t2 = ev.tier2_evaluate(cu, {"material_id": "cu-1", "formula": "Cu"}, t1, tmp_path / "t2")
    assert t2["status"] == "OK"
    assert "energy_per_atom_eV" in t2


def test_vasp_and_qe_io_writers_and_convergence_parsers(tmp_path):
    si = bulk("Si", "diamond", a=5.43)
    vdir = tmp_path / "vasp_case"
    files = write_vasp_inputs(si, vdir, encut=500, ispin=1, icorelevel=1, lorbit=11)
    assert files["POSCAR"].is_file() and files["INCAR"].is_file() and files["KPOINTS"].is_file()
    assert "ICORELEVEL" in files["INCAR"].read_text(encoding="utf-8")

    # Mock converged OUTCAR + core levels
    (vdir / "OUTCAR").write_text(
        """
  free  energy   TOTEN  =       -10.842100 eV
------------------------ aborting loop because EDIFF is reached ----------------------------------------
 the core state eigenenergies are
   1-  1s -1780.1000  2s -130.5000
   2-  1s -1780.3000  2s -130.5000

 E-fermi : 5.1000
""",
        encoding="utf-8",
    )
    parsed_v = parse_vasp_output(vdir)
    assert parsed_v["converged"] is True
    assert parsed_v["total_energy_eV"] == -10.8421
    assert parsed_v["core_deepest_mean_eV"] == -1780.2

    # Unconverged OUTCAR must return converged=False
    vbad = tmp_path / "vasp_bad"
    vbad.mkdir()
    (vbad / "OUTCAR").write_text("NELM = 60 reached without convergence\n", encoding="utf-8")
    assert parse_vasp_output(vbad)["converged"] is False

    # QE SCF writer & parser
    qdir = tmp_path / "qe_case"
    in_p = write_qe_scf_input(si, qdir / "scf.in", pseudo_map={"Si": "Si.upf"})
    assert "disk_io = 'none'" in in_p.read_text(encoding="utf-8")

    out_p = qdir / "scf.out"
    out_p.write_text(
        """
     convergence has been achieved in  11 iterations
!    total energy              =     -15.80000000 Ry
     highest occupied, lowest unoccupied level (ev):     6.1000    7.2500
     JOB DONE.
""",
        encoding="utf-8",
    )
    parsed_q = parse_qe_scf_output(out_p)
    assert parsed_q["converged"] is True
    assert abs(parsed_q["band_gap_eV"] - 1.15) < 1e-6


def test_slurm_script_generation_pmi_strip_and_checkpoint_resume(tmp_path):
    script = render_slurm_array_script(
        project_dir=tmp_path,
        skill_scripts_dir=SCRIPTS_DIR,
        evaluator_spec="ase_mlip",
        partition="cpu_prod",
        num_shards=8,
    )
    assert "#SBATCH --array=1-8" in script
    assert "trap 'rm -rf" in script
    assert "UHTS_SCRATCH_DIR=\"/tmp/uhts_" in script

    clean_env = make_clean_subenv(threads=4)
    for bad_prefix in ("SLURM_", "PMI_", "I_MPI_"):
        assert not any(k.startswith(bad_prefix) for k in clean_env)

    # Verify checkpoint resume skips OK items and retries ERROR items, and wipes /tmp scratch
    recipe = load_recipe(RECIPES_DIR / "finite_temp_bandgap.yaml")
    cif_p = tmp_path / "Si.cif"
    write(str(cif_p), bulk("Si", "diamond", a=5.43))

    calls = {"count": 0}
    scratch_seen: list[Path] = []

    class CountingEval(BaseHTSEvaluator):
        EVALUATOR_VERSION = "1.0.0"
        SUPPORTED_METRICS = frozenset({"dEg_100_500_meV"})

        def tier1_evaluate(self, atoms, meta, scratch_dir):
            calls["count"] += 1
            scratch_dir.mkdir(parents=True, exist_ok=True)
            (scratch_dir / "huge.tmp").write_text("junk", encoding="utf-8")
            scratch_seen.append(scratch_dir.parent)
            if meta["material_id"] == "m2" and calls["count"] == 2:
                raise RuntimeError("transient error")
            return {"status": "OK", "converged": True, "tier1_score": 100.0, "pass_tier1": True, "min_dmin_ratio": 0.95, "max_strain_pct": 1.0}

        def tier2_evaluate(self, atoms, meta, tier1_result, scratch_dir):
            return {"status": "OK", "converged": True, "target_value": 100.0, "dEg_100_500_meV": 100.0, "label": "positive", "min_dmin_ratio": 0.95, "max_strain_pct": 1.0}

    rows = [
        {"material_id": "m1", "formula": "Si", "chemsys": "Si", "sg_symbol": "Fd-3m", "cif_path": str(cif_p)},
        {"material_id": "m2", "formula": "Si", "chemsys": "Si", "sg_symbol": "Fd-3m", "cif_path": str(cif_p)},
    ]
    fdir = tmp_path / "funnel"
    ev = CountingEval(recipe)
    run_sharded_funnel(rows, ev, recipe, fdir, scratch_root=tmp_path / "scratch")
    assert calls["count"] == 2
    assert all(not p.exists() for p in scratch_seen)  # /tmp scratch completely cleaned!

    prog1 = summarize_checkpoint_progress(2, fdir)
    assert prog1["ok"] == 1 and prog1["error"] == 1

    # Re-run: m1 MUST be skipped from cache, m2 MUST be retried and succeed!
    run_sharded_funnel(rows, ev, recipe, fdir, scratch_root=tmp_path / "scratch")
    assert calls["count"] == 3
    prog2 = summarize_checkpoint_progress(2, fdir)
    assert prog2["ok"] == 2 and prog2["error"] == 0 and prog2["pct_complete"] == 100.0
