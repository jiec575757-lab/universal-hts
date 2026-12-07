"""Production VASP HPC Evaluator plugin with automatic ALGO=All retry and heavy-file cleanup."""
from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path
from typing import Any

from ase import Atoms

from lib.dft_io import parse_vasp_output, write_vasp_inputs
from lib.evaluator_base import BaseHTSEvaluator

HEAVY_VASP_FILES = ("WAVECAR", "CHGCAR", "CHG", "AECCAR0", "AECCAR1", "AECCAR2", "ELFCAR")


class VASPHPCEvaluator(BaseHTSEvaluator):
    """Generic VASP 6.x Tier-2 evaluator with POTCAR assembly, convergence retry, and disk hygiene.

    Environment variables:
      - VASP_CMD: e.g. 'mpirun -np 36 vasp_std'
      - VASP_POTCAR_ROOT: directory containing <Element>/POTCAR folders
    """

    def __init__(self, recipe: dict[str, Any]):
        super().__init__(recipe)
        self.vasp_cmd = os.environ.get("VASP_CMD", "vasp_std")
        self.potcar_root = os.environ.get("VASP_POTCAR_ROOT", "")

    def _assemble_potcar(self, atoms: Atoms, run_dir: Path) -> None:
        if not self.potcar_root:
            return
        root = Path(self.potcar_root)
        uniq = list(dict.fromkeys(atoms.get_chemical_symbols()))
        chunks = []
        for el in uniq:
            p = root / el / "POTCAR"
            if not p.is_file():
                raise FileNotFoundError(f"POTCAR missing for element '{el}' at {p}")
            chunks.append(p.read_text(encoding="utf-8", errors="ignore"))
        (run_dir / "POTCAR").write_text("".join(chunks), encoding="utf-8")

    def _cleanup_heavy(self, run_dir: Path) -> None:
        for fname in HEAVY_VASP_FILES:
            fp = run_dir / fname
            if fp.is_file():
                fp.unlink()

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        # Pass-through Tier-1 when running direct VASP; override or chain with MLIP for large pools
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": 0.0,
            "pass_tier1": True,
            "min_dmin_ratio": 1.0,
            "max_strain_pct": 0.0,
        }

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        run_dir = scratch_dir / "vasp_run"
        write_vasp_inputs(atoms, run_dir, algo="Normal")
        self._assemble_potcar(atoms, run_dir)

        try:
            cmd = shlex.split(self.vasp_cmd)
            subprocess.run(cmd, cwd=run_dir, check=False, capture_output=True, text=True)
            parsed = parse_vasp_output(run_dir)
            if not parsed["converged"]:
                # Automatic convergence rescue with ALGO=All and ISYM=-1
                write_vasp_inputs(atoms, run_dir, algo="All", extra_incar={"ISYM": -1})
                subprocess.run(cmd, cwd=run_dir, check=False, capture_output=True, text=True)
                parsed = parse_vasp_output(run_dir)
        finally:
            self._cleanup_heavy(run_dir)

        target_key = self.recipe["funnel"]["target_metric"]
        val = parsed.get("band_gap_eV") if parsed.get("band_gap_eV") is not None else parsed.get("total_energy_eV")
        mode = self.recipe["funnel"]["classification_mode"]
        thr = float(self.recipe["funnel"].get("positive_threshold", 0.0))
        label = "unknown"
        if val is not None:
            label = ("positive" if val < thr else "negative") if mode == "threshold_lt" else ("positive" if val > thr else "negative")

        return {
            "status": parsed["status"],
            "converged": parsed["converged"],
            "convergence_reason": parsed["convergence_reason"],
            "target_value": val,
            target_key: val,
            "band_gap_eV": parsed.get("band_gap_eV"),
            "core_deepest_mean_eV": parsed.get("core_deepest_mean_eV"),
            "label": label,
            "min_dmin_ratio": float(tier1_result.get("min_dmin_ratio", 1.0)),
            "max_strain_pct": float(tier1_result.get("max_strain_pct", 0.0)),
        }
