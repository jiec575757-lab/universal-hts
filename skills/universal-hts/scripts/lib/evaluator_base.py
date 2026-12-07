"""Pluggable BaseHTSEvaluator contract and dynamic plugin loader for universal-hts."""
from __future__ import annotations

import importlib.util
import inspect
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from ase import Atoms
from ase.neighborlist import neighbor_list


class BaseHTSEvaluator(ABC):
    """Abstract plugin interface connecting any domain calculator to the fixed 7-stage HTS engine."""

    def __init__(self, recipe: dict[str, Any]):
        self.recipe = recipe

    @abstractmethod
    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        """Fast surrogate / MLIP / symmetry evaluation.

        Must return a dict containing at least:
          - status: 'OK' | 'ERROR' | 'UNSTABLE'
          - converged: bool
          - tier1_score: float
          - pass_tier1: bool
        """

    @abstractmethod
    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        """High-fidelity first-principles confirmation.

        Must return a dict containing at least:
          - status: 'OK' | 'ERROR'
          - converged: bool
          - target_value: float (also stored under recipe['funnel']['target_metric'])
          - label: 'positive' | 'negative' | 'neutral'
          - min_dmin_ratio: float
          - max_strain_pct: float
        """


class BuiltInStructureEvaluator(BaseHTSEvaluator):
    """Deterministic zero-dependency demo evaluator (uses periodic coordination & volume per atom).

    Ideal for dry-runs, CI tests, and verifying end-to-end funnel/QA wiring before attaching heavy DFT/MLIP.
    """

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        vol_per_atom = float(atoms.get_volume() / max(len(atoms), 1))
        _, _, dd = neighbor_list("ijd", atoms, cutoff=6.0)
        valid = dd[dd > 1e-6]
        dmin = float(valid.min()) if len(valid) else 2.5
        score = round(vol_per_atom * 0.5, 4)
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": score,
            "pass_tier1": True,
            "dmin_A": round(dmin, 4),
            "min_dmin_ratio": 0.95,
            "max_strain_pct": 1.2,
        }

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        target_key = self.recipe["funnel"]["target_metric"]
        mode = self.recipe["funnel"]["classification_mode"]
        thr = float(self.recipe["funnel"].get("positive_threshold", 0.0))
        val = round(float(tier1_result["tier1_score"]) * 1.02, 4)
        if mode == "threshold_lt":
            label = "positive" if val < thr else "negative"
        else:
            label = "positive" if val > thr else "negative"
        return {
            "status": "OK",
            "converged": True,
            "target_value": val,
            target_key: val,
            "label": label,
            "min_dmin_ratio": float(tier1_result.get("min_dmin_ratio", 0.95)),
            "max_strain_pct": float(tier1_result.get("max_strain_pct", 1.2)),
        }


def load_evaluator(spec: str | Path, recipe: dict[str, Any]) -> BaseHTSEvaluator:
    """Load an evaluator plugin by short name ('builtin_demo', 'ase_mlip', 'vasp_hpc', 'qe_hpc') or Python file path."""
    name = str(spec).strip()
    if name == "builtin_demo":
        return BuiltInStructureEvaluator(recipe)
    if name == "ase_mlip":
        from plugins.ase_mlip_evaluator import ASEMlipEvaluator
        return ASEMlipEvaluator(recipe)
    if name == "vasp_hpc":
        from plugins.vasp_evaluator import VASPHPCEvaluator
        return VASPHPCEvaluator(recipe)
    if name == "qe_hpc":
        from plugins.qe_evaluator import QEHPCEvaluator
        return QEHPCEvaluator(recipe)

    p = Path(spec).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Evaluator plugin file not found: {p}")
    mod_spec = importlib.util.spec_from_file_location("uhts_user_evaluator", str(p))
    if mod_spec is None or mod_spec.loader is None:
        raise RuntimeError(f"Could not import evaluator module from {p}")
    module = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(module)

    candidates = [
        obj
        for _, obj in inspect.getmembers(module, inspect.isclass)
        if issubclass(obj, BaseHTSEvaluator) and obj is not BaseHTSEvaluator
    ]
    if not candidates:
        raise RuntimeError(f"No BaseHTSEvaluator subclass found in {p}")
    return candidates[0](recipe)
