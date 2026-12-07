"""Generic ASE / MLIP Evaluator plugin strictly scoped to total energy per atom (energy_per_atom_eV)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
from ase import Atoms
from ase.filters import FrechetCellFilter
from ase.neighborlist import neighbor_list
from ase.optimize import BFGS

from lib.evaluator_base import BaseHTSEvaluator


def _min_dist(atoms: Atoms) -> float:
    cutoff = float(max(atoms.cell.lengths()) * 1.1 + 1.0)
    _, _, dd = neighbor_list("ijd", atoms, cutoff=cutoff)
    valid = dd[dd > 1e-6]
    return float(valid.min()) if len(valid) else float("inf")


def _build_ase_calculator(backend: str):
    b = backend.strip().lower()
    if b == "emt":
        from ase.calculators.emt import EMT
        return EMT()
    if b == "lj":
        from ase.calculators.lj import LennardJones
        return LennardJones(sigma=2.4, epsilon=0.05)
    if b == "mattersim":
        from mattersim.forcefield import MatterSimCalculator
        model_path = os.environ.get("MATTERSIM_MODEL_PATH", "")
        device = os.environ.get("UHTS_DEVICE", "cpu")
        return MatterSimCalculator(load_path=model_path, device=device) if model_path else MatterSimCalculator(device=device)
    if b == "mace":
        from mace.calculators import mace_mp
        return mace_mp(device=os.environ.get("UHTS_DEVICE", "cpu"))
    raise ValueError(f"Unsupported UHTS_MLIP_BACKEND='{backend}'. Supported: emt, lj, mattersim, mace.")


class ASEMlipEvaluator(BaseHTSEvaluator):
    """Runs real ASE/MLIP structural relaxation; strictly declares SUPPORTED_METRICS = {'energy_per_atom_eV'}."""

    EVALUATOR_VERSION = "2.1.0"
    SUPPORTED_METRICS = frozenset({"energy_per_atom_eV"})

    def __init__(self, recipe: dict[str, Any], backend: str | None = None):
        super().__init__(recipe)
        self.backend = backend or os.environ.get("UHTS_MLIP_BACKEND", "lj")
        self._calc = None

    @property
    def calc(self):
        if self._calc is None:
            self._calc = _build_ase_calculator(self.backend)
        return self._calc

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        a0 = atoms.copy()
        d0 = _min_dist(a0)
        par0 = a0.cell.cellpar()

        a = a0.copy()
        a.calc = self.calc
        opt = BFGS(FrechetCellFilter(a), logfile=None)
        fmax = float(os.environ.get("UHTS_RELAX_FMAX", "0.02"))
        steps = int(os.environ.get("UHTS_RELAX_STEPS", "40"))
        converged = bool(opt.run(fmax=fmax, steps=steps))

        e_per_atom = float(a.get_potential_energy() / max(len(a), 1))
        d1 = _min_dist(a)
        par1 = a.cell.cellpar()
        strain_pct = float(np.max(np.abs(par1[:3] / np.maximum(par0[:3], 1e-6) - 1.0)) * 100.0)
        dmin_ratio = float(d1 / max(d0, 1e-6))

        return {
            "status": "OK",
            "converged": converged,
            "tier1_score": round(e_per_atom, 5),
            "pass_tier1": converged and dmin_ratio >= 0.75 and strain_pct <= 20.0,
            "energy_per_atom_eV": round(e_per_atom, 5),
            "min_dmin_ratio": round(dmin_ratio, 4),
            "max_strain_pct": round(strain_pct, 3),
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
        mode = self.recipe["funnel"]["classification_mode"]
        thr = float(self.recipe["funnel"].get("positive_threshold", 0.0))
        val = float(tier1_result["energy_per_atom_eV"])
        label = ("positive" if val < thr else "negative") if mode == "threshold_lt" else ("positive" if val > thr else "negative")
        return {
            "status": "OK",
            "converged": bool(tier1_result.get("converged", False)),
            "target_value": val,
            target_key: val,
            "label": label,
            "min_dmin_ratio": float(tier1_result["min_dmin_ratio"]),
            "max_strain_pct": float(tier1_result["max_strain_pct"]),
        }
