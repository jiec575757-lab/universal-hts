"""Production VASP HPC Evaluator strictly scoped to static band_gap_eV and total_energy_eV."""
from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path
from typing import Any

from ase import Atoms

from lib.dft_io import parse_vasp_output, write_vasp_inputs
from lib.evaluator_base import BaseHTSEvaluator, MetricContractError

HEAVY_VASP_FILES = ("WAVECAR", "CHGCAR", "CHG", "AECCAR0", "AECCAR1", "AECCAR2", "ELFCAR")


class VASPHPCEvaluator(BaseHTSEvaluator):
    """Generic VASP 6.x static SCF evaluator strictly supporting {'band_gap_eV', 'total_energy_eV'}.

    Refuses to run on recipes requesting domain-specific derived quantities (such as spontaneous
    polarization, lattice thermal conductivity, or finite-T dEg) so physical observables can NEVER
    be silently mislabeled.
    """

    EVALUATOR_VERSION = "2.1.0"
    SUPPORTED_METRICS = frozenset({"band_gap_eV", "total_energy_eV"})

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
        self.validate_metric_contract()
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": None,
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
        self.validate_metric_contract()
        target_key = self.recipe["funnel"]["target_metric"]
        run_dir = scratch_dir / "vasp_run"
        write_vasp_inputs(atoms, run_dir, algo="Normal")
        self._assemble_potcar(atoms, run_dir)

        try:
            cmd = shlex.split(self.vasp_cmd)
            subprocess.run(cmd, cwd=run_dir, check=False, capture_output=True, text=True)
            parsed = parse_vasp_output(run_dir)
            if not parsed["converged"]:
                write_vasp_inputs(atoms, run_dir, algo="All", extra_incar={"ISYM": -1})
                subprocess.run(cmd, cwd=run_dir, check=False, capture_output=True, text=True)
                parsed = parse_vasp_output(run_dir)
        finally:
            self._cleanup_heavy(run_dir)

        # Strictly extract ONLY the exact physical quantity declared in recipe['funnel']['target_metric']
        if target_key == "band_gap_eV":
            val = parsed.get("band_gap_eV")
        elif target_key == "total_energy_eV":
            val = parsed.get("total_energy_eV")
        else:
            raise MetricContractError(f"Unsupported metric '{target_key}' for VASPHPCEvaluator")

        mode = self.recipe["funnel"]["classification_mode"]
        thr = float(self.recipe["funnel"].get("positive_threshold", 0.0))
        label = "unknown"
        if parsed["converged"] and val is not None:
            label = ("positive" if val < thr else "negative") if mode == "threshold_lt" else ("positive" if val > thr else "negative")

        return {
            "status": parsed["status"],
            "converged": parsed["converged"],
            "convergence_reason": parsed["convergence_reason"],
            "target_value": val,
            target_key: val,
            "band_gap_eV": parsed.get("band_gap_eV"),
            "total_energy_eV": parsed.get("total_energy_eV"),
            "core_deepest_mean_eV": parsed.get("core_deepest_mean_eV"),
            "label": label,
            "min_dmin_ratio": float(tier1_result.get("min_dmin_ratio", 1.0)),
            "max_strain_pct": float(tier1_result.get("max_strain_pct", 0.0)),
        }
