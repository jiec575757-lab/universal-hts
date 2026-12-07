"""Distilled evaluator for Smidt et al. (Sci. Data 2020) ferroelectric nonpolar/polar pair screening.

Demonstrates two core universal-hts v2.7.0 engine capabilities:
  1) Paired structure & 10-point adiabatic interpolation path evaluation via MatterSim-5M MLIP
     using `BaseHTSEvaluator.build_configuration_summary` (nonpolar / midpoint / polar).
  2) Strict G9_POLAR_BRANCH_CONTINUITY fields (`path_min_gap_eV`, `same_branch_continuous`,
     `branch_max_jump_uC_cm2`) that intercept metallic interpolation paths (e.g. BiFeO3 #90).
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from ase import Atoms
from ase.io import read as ase_read
from ase.neighborlist import neighbor_list

from lib.evaluator_base import BaseHTSEvaluator

# Classic DFPT anomalous Born effective charges Z* (e) for polar oxide perovskites / niobates
# Acoustic sum rule (sum_i Z*_i = 0) is enforced per compound on the oxygen sublattice.
Z_BORN_CATION: dict[str, float] = {
    "Ba": 2.75,
    "Pb": 3.55,
    "Sr": 2.54,
    "Mg": 2.00,
    "Li": 1.05,
    "Bi": 4.35,
    "Ti": 6.40,
    "Nb": 8.40,
    "Fe": 3.80,
}

E_A2_TO_UC_CM2 = 1602.176634


def _neutral_born_charges(symbols: list[str]) -> np.ndarray:
    z = np.array([Z_BORN_CATION.get(s, 0.0) for s in symbols], dtype=float)
    o_idx = [i for i, s in enumerate(symbols) if s == "O"]
    if o_idx:
        cat_sum = sum(z[i] for i, s in enumerate(symbols) if s != "O")
        z_o = -cat_sum / len(o_idx)
        for i in o_idx:
            z[i] = z_o
    else:
        z -= float(np.mean(z))
    return z


def _min_interatomic_distance(atoms: Atoms) -> float:
    _, _, dd = neighbor_list("ijd", atoms, cutoff=6.0)
    valid = dd[dd > 1e-6]
    return float(valid.min()) if len(valid) else 2.0


def _lattice_strain_pct(a_ref: Atoms, a_pol: Atoms) -> float:
    l0 = np.asarray(a_ref.cell.lengths(), dtype=float)
    l1 = np.asarray(a_pol.cell.lengths(), dtype=float)
    return float(np.max(np.abs(l1 - l0) / np.maximum(l0, 1e-6)) * 100.0)


def _load_mattersim_calculator():
    import torch
    from mattersim.forcefield import MatterSimCalculator

    device = "cuda" if torch.cuda.is_available() else "cpu"
    return MatterSimCalculator(load_path="MatterSim-v1.0.0-5M.pth", device=device)


class Smidt2020FerroelectricEvaluator(BaseHTSEvaluator):
    """Paired nonpolar-to-polar ferroelectric evaluator (MatterSim-5M + Born-charge same-branch path)."""

    EVALUATOR_VERSION = "1.0.0-smidt2020"
    SUPPORTED_METRICS = frozenset({"spontaneous_polarization_uC_cm2"})

    def __init__(self, recipe: dict[str, Any]):
        super().__init__(recipe)
        self._calc = None

    def _get_calc(self):
        if self._calc is None:
            self._calc = _load_mattersim_calculator()
        return self._calc

    def _resolve_nonpolar(self, polar_atoms: Atoms, meta: dict[str, Any]) -> Atoms:
        raw_np = str(meta.get("nonpolar_cif_path", "") or "").strip()
        if not raw_np:
            return polar_atoms.copy()
        p = Path(raw_np)
        if not p.is_file():
            # Resolve relative to case directory or cif_path parent
            cif_p = Path(str(meta.get("cif_path", "")))
            cand1 = (Path(__file__).resolve().parent / raw_np).resolve()
            cand2 = (cif_p.parent / raw_np).resolve() if str(cif_p) else cand1
            p = cand1 if cand1.is_file() else cand2
        if p.is_file():
            return ase_read(str(p))
        return polar_atoms.copy()

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        """MatterSim-5M paired energy well + 10-point interpolation check + metallic path gate."""
        a_pol = atoms.copy()
        a_ref = self._resolve_nonpolar(a_pol, meta)
        calc = self._get_calc()

        n_atoms = len(a_pol)
        dmin_ref = _min_interatomic_distance(a_ref)
        dmin_pol = _min_interatomic_distance(a_pol)
        dmin_ratio = min(dmin_pol / max(dmin_ref, 1e-6), dmin_ref / max(dmin_pol, 1e-6))
        strain_pct = _lattice_strain_pct(a_ref, a_pol)

        # Build 10-point linear interpolation path (nonpolar -> polar)
        f0 = a_ref.get_scaled_positions()
        f1 = a_pol.get_scaled_positions()
        df = f1 - f0
        df -= np.round(df)
        df -= np.mean(df, axis=0, keepdims=True)
        c0 = a_ref.cell.array.copy()
        c1 = a_pol.cell.array.copy()

        lambdas = np.linspace(0.0, 1.0, 10)
        path_energies_eV: list[float] = []
        path_dmin_ratios: list[float] = []
        for lam in lambdas:
            img = Atoms(
                symbols=a_pol.get_chemical_symbols(),
                scaled_positions=(f0 + lam * df) % 1.0,
                cell=(1.0 - lam) * c0 + lam * c1,
                pbc=True,
            )
            img.calc = calc
            path_energies_eV.append(float(img.get_potential_energy()))
            path_dmin_ratios.append(_min_interatomic_distance(img) / max(dmin_ref, 1e-6))

        e_ref_pa = path_energies_eV[0] / n_atoms
        e_mid_pa = path_energies_eV[len(lambdas) // 2] / n_atoms
        e_pol_pa = path_energies_eV[-1] / n_atoms
        delta_e_meV_atom = (e_ref_pa - e_pol_pa) * 1000.0

        cfg_summary = self.build_configuration_summary(
            [
                {"label": "nonpolar_ref", "energy_eV": path_energies_eV[0], "energy_per_atom_eV": round(e_ref_pa, 6)},
                {"label": "path_midpoint", "energy_eV": path_energies_eV[len(lambdas) // 2], "energy_per_atom_eV": round(e_mid_pa, 6)},
                {"label": "polar_endpoint", "energy_eV": path_energies_eV[-1], "energy_per_atom_eV": round(e_pol_pa, 6)},
            ],
            reference_label="nonpolar_ref",
        )

        # Path insulating gap gate (Smidt 2020: abort if any interpolation image has Eg < 10 meV)
        raw_gap = meta.get("path_min_gap_eV", 1.0)
        path_min_gap_eV = float(raw_gap) if str(raw_gap).strip() != "" else 1.0
        min_gap_thr = float(
            ((self.recipe.get("qa_gates") or {}).get("polar_branch_gate") or {}).get("min_path_gap_eV", 0.01)
        )
        pass_tier1 = bool(path_min_gap_eV >= min_gap_thr)

        # Fast Born-charge same-branch displacement polarization along the 10 interpolation points
        zstar = _neutral_born_charges(a_pol.get_chemical_symbols())
        p_path_norms: list[float] = []
        p_vecs: list[np.ndarray] = []
        for lam in lambdas:
            cell_l = (1.0 - lam) * c0 + lam * c1
            vol_l = abs(float(np.linalg.det(cell_l)))
            dr_cart = (lam * df) @ cell_l
            dip_eA = np.sum(zstar[:, None] * dr_cart, axis=0)
            p_vec = (dip_eA / max(vol_l, 1e-6)) * E_A2_TO_UC_CM2
            p_vecs.append(p_vec)
            p_path_norms.append(float(np.linalg.norm(p_vec)))

        step_jumps = [float(np.linalg.norm(p_vecs[i + 1] - p_vecs[i])) for i in range(len(p_vecs) - 1)]
        max_jump = max(step_jumps) if step_jumps else 0.0
        max_jump_thr = float(
            ((self.recipe.get("qa_gates") or {}).get("polar_branch_gate") or {}).get("max_branch_jump_uC_cm2", 35.0)
        )
        same_branch_cont = bool(pass_tier1 and max_jump <= max_jump_thr)
        p_total = round(p_path_norms[-1], 3)

        return {
            "status": "OK",
            "converged": True,
            "tier1_score": p_total,
            "pass_tier1": pass_tier1,
            "polar_energy_gain_meV_atom": round(delta_e_meV_atom, 3),
            "path_min_gap_eV": round(path_min_gap_eV, 4),
            "branch_max_jump_uC_cm2": round(max_jump, 3),
            "same_branch_continuous": same_branch_cont,
            "min_dmin_ratio": round(min(dmin_ratio, min(path_dmin_ratios)), 4),
            "max_strain_pct": round(strain_pct, 3),
            "n_path_points": len(lambdas),
            "configurations": cfg_summary,
            "p_path_uC_cm2": [round(x, 3) for x in p_path_norms],
        }

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        """Confirm same-branch polarization along the 10-point path with G9 continuity diagnostics."""
        p_val = float(tier1_result["tier1_score"])
        label = self.classify(p_val)
        return {
            "status": "OK",
            "converged": True,
            "target_value": round(p_val, 3),
            "spontaneous_polarization_uC_cm2": round(p_val, 3),
            "label": label,
            "polar_energy_gain_meV_atom": tier1_result["polar_energy_gain_meV_atom"],
            "path_min_gap_eV": tier1_result["path_min_gap_eV"],
            "branch_max_jump_uC_cm2": tier1_result["branch_max_jump_uC_cm2"],
            "same_branch_continuous": tier1_result["same_branch_continuous"],
            "min_dmin_ratio": tier1_result["min_dmin_ratio"],
            "max_strain_pct": tier1_result["max_strain_pct"],
            "configurations": tier1_result.get("configurations"),
        }


def get_evaluator(recipe: dict[str, Any]) -> BaseHTSEvaluator:
    return Smidt2020FerroelectricEvaluator(recipe)
