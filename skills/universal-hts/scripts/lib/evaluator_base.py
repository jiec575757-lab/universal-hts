"""Pluggable BaseHTSEvaluator contract with strict physical-metric validation and dynamic plugin loader."""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from ase import Atoms
from ase.neighborlist import neighbor_list


class MetricContractError(ValueError):
    """Raised when an evaluator cannot physically produce the recipe's declared target_metric."""


class BaseHTSEvaluator(ABC):
    """Abstract plugin interface connecting any domain calculator to the fixed 7-stage HTS engine.

    Subclasses MUST declare `SUPPORTED_METRICS` (exact metric names the plugin physically computes)
    and `EVALUATOR_VERSION` (used to invalidate stale checkpoints when physics logic changes).
    """

    EVALUATOR_VERSION: str = "1.0.0"
    SUPPORTED_METRICS: frozenset[str] = frozenset()
    IS_DEMO_ONLY: bool = False

    def __init__(self, recipe: dict[str, Any]):
        self.recipe = recipe

    def get_source_fingerprint(self) -> str:
        """Return a stable fingerprint of evaluator class, version, and source file."""
        cls = self.__class__
        ident = f"{cls.__module__}.{cls.__qualname__}:{cls.EVALUATOR_VERSION}"
        try:
            src_file = inspect.getsourcefile(cls)
            if src_file and Path(src_file).is_file():
                digest = hashlib.sha256(Path(src_file).read_bytes()).hexdigest()[:16]
                return f"{ident}:{digest}"
        except Exception:
            pass
        return ident

    def validate_metric_contract(self, allow_demo: bool = False) -> None:
        """Enforce that this evaluator physically produces recipe['funnel']['target_metric']."""
        target_metric = str(self.recipe["funnel"]["target_metric"])
        cls_name = self.__class__.__name__

        if self.IS_DEMO_ONLY and not allow_demo:
            raise MetricContractError(
                f"Evaluator '{cls_name}' is a DEMO-ONLY stub (IS_DEMO_ONLY=True) and cannot be used "
                f"for production screening of '{target_metric}'. Pass --allow-demo for dry-run tests "
                f"only, or wire a real domain evaluator."
            )

        if not self.IS_DEMO_ONLY:
            if not self.SUPPORTED_METRICS:
                raise MetricContractError(
                    f"Evaluator '{cls_name}' declares an empty SUPPORTED_METRICS set. "
                    f"Explicitly list the physical metrics this plugin computes."
                )
            if target_metric not in self.SUPPORTED_METRICS:
                raise MetricContractError(
                    f"Physical metric mismatch: recipe requires '{target_metric}', but evaluator "
                    f"'{cls_name}' only physically computes {sorted(self.SUPPORTED_METRICS)}. "
                    f"Refusing to mislabel a different physical observable as '{target_metric}'."
                )

    def classify(self, value: float) -> str:
        """Classify a finite target observable according to recipe['funnel']['classification_mode']."""
        import math

        if value is None or not math.isfinite(float(value)):
            return "error"
        val = float(value)
        funnel = self.recipe.get("funnel") or {}
        mode = str(funnel.get("classification_mode", "threshold_gt")).strip()
        if mode == "threshold_lt":
            thr = float(funnel.get("positive_threshold", 0.0))
            return "positive" if val < thr else "negative"
        if mode == "range":
            bounds = funnel.get("positive_range")
            if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
                return "positive" if float(bounds[0]) <= val <= float(bounds[1]) else "negative"
            thr = float(funnel.get("positive_threshold", 0.0))
            return "positive" if abs(val) <= thr else "negative"
        # threshold_gt or monotonic_inc
        thr = float(funnel.get("positive_threshold", 0.0))
        return "positive" if val > thr else "negative"

    @staticmethod
    def build_configuration_summary(
        branches: list[dict[str, Any]],
        *,
        reference_label: str | None = None,
    ) -> dict[str, Any]:
        """Standardize multi-configuration evaluation (e.g., FM/AFM spin orders, polar/nonpolar pairs).

        Each branch entry should contain at least `label` and `energy_eV` (optional: `energy_per_atom_eV`,
        `magnetic_moment_uB`, `converged`, `meta`). Returns ground-state label, relative energies (meV),
        and normalized branch records suitable for `diagnostics['configurations']`.
        """
        valid = [b for b in branches if b.get("energy_eV") is not None]
        if not valid:
            return {
                "n_configurations": len(branches),
                "ground_state_label": None,
                "energy_spread_meV": None,
                "branches": branches,
            }
        gs = min(valid, key=lambda b: float(b["energy_eV"]))
        e_min = float(gs["energy_eV"])
        ref_e = e_min
        if reference_label is not None:
            for b in valid:
                if str(b.get("label")) == reference_label:
                    ref_e = float(b["energy_eV"])
                    break
        norm_branches = []
        for b in branches:
            rec = dict(b)
            if rec.get("energy_eV") is not None:
                e_val = float(rec["energy_eV"])
                rec["delta_E_from_gs_meV"] = round((e_val - e_min) * 1000.0, 4)
                rec["delta_E_from_ref_meV"] = round((e_val - ref_e) * 1000.0, 4)
            norm_branches.append(rec)
        e_max = max(float(b["energy_eV"]) for b in valid)
        return {
            "n_configurations": len(norm_branches),
            "ground_state_label": str(gs.get("label")),
            "ground_state_energy_eV": round(e_min, 6),
            "energy_spread_meV": round((e_max - e_min) * 1000.0, 4),
            "branches": norm_branches,
        }

    @abstractmethod
    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        """Fast surrogate / MLIP / symmetry evaluation."""

    @abstractmethod
    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        """High-fidelity first-principles confirmation."""


class BuiltInStructureEvaluator(BaseHTSEvaluator):
    """Deterministic zero-dependency DEMO evaluator for dry-runs and CI wiring tests ONLY.

    Marked IS_DEMO_ONLY=True: refused in production unless --allow-demo is explicitly passed.
    """

    EVALUATOR_VERSION = "2.1.0-demo"
    IS_DEMO_ONLY = True
    SUPPORTED_METRICS = frozenset({"demo_volume_metric"})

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
        label = ("positive" if val < thr else "negative") if mode == "threshold_lt" else ("positive" if val > thr else "negative")
        return {
            "status": "OK",
            "converged": True,
            "is_demo_result": True,
            "target_value": val,
            target_key: val,
            "label": label,
            "min_dmin_ratio": float(tier1_result.get("min_dmin_ratio", 0.95)),
            "max_strain_pct": float(tier1_result.get("max_strain_pct", 1.2)),
        }


def load_evaluator(
    spec: str | Path,
    recipe: dict[str, Any],
    allow_demo: bool = False,
    validate_contract: bool = True,
) -> BaseHTSEvaluator:
    """Load an evaluator plugin and enforce its physical-metric contract."""
    name = str(spec).strip()
    if name == "builtin_demo":
        ev: BaseHTSEvaluator = BuiltInStructureEvaluator(recipe)
    elif name == "ase_mlip":
        from plugins.ase_mlip_evaluator import ASEMlipEvaluator
        ev = ASEMlipEvaluator(recipe)
    elif name == "vasp_hpc":
        from plugins.vasp_evaluator import VASPHPCEvaluator
        ev = VASPHPCEvaluator(recipe)
    elif name == "qe_hpc":
        from plugins.qe_evaluator import QEHPCEvaluator
        ev = QEHPCEvaluator(recipe)
    else:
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
        ev = candidates[0](recipe)

    if validate_contract:
        ev.validate_metric_contract(allow_demo=allow_demo)
    return ev
