"""Real MatterSim + Phonopy (Slack) + Phono3py (3-phonon BTE) evaluator for Seko et al. (PRL 2015).

Physical observables computed:
  - Tier 1 (fast proxy): Acoustic Debye temperature + quasi-harmonic mode Gruneisen parameter -> Slack kappa_L(300 K)
  - Tier 2 (anharmonic BTE): 2nd/3rd-order force constants via Phono3py -> 3-phonon RTA kappa_L(300 K) in W/(m*K)
"""
from __future__ import annotations

import math
import os
import sys
import warnings
from pathlib import Path
from typing import Any

import numpy as np
from ase import Atoms
from ase.filters import FrechetCellFilter
from ase.optimize import BFGS

# Locate universal-hts scripts dir dynamically
_THIS = Path(__file__).resolve()
_UHTS_SCRIPTS = _THIS.parents[3] / "scripts"
if _UHTS_SCRIPTS.is_dir() and str(_UHTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_UHTS_SCRIPTS))

from lib.evaluator_base import BaseHTSEvaluator

_CALC_CACHE: dict[str, Any] = {}

# Physical constants (SI)
_HBAR_JS = 1.054571817e-34
_KB_JK = 1.380649e-23
_AMU_KG = 1.66053906660e-27
_THZ_TO_RADS = 2.0 * math.pi * 1.0e12
_ANG_TO_M = 1.0e-10


def _get_mattersim_calculator():
    """Return a process-cached MatterSimCalculator (GPU if available, else CPU)."""
    import torch
    from mattersim.forcefield import MatterSimCalculator

    device = os.environ.get("UHTS_DEVICE", "cuda" if torch.cuda.is_available() else "cpu")
    model_path = os.environ.get("UHTS_MATTERSIM_MODEL", "MatterSim-v1.0.0-5M.pth")
    key = f"{model_path}@{device}"
    if key not in _CALC_CACHE:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            _CALC_CACHE[key] = MatterSimCalculator(load_path=model_path, device=device)
    return _CALC_CACHE[key]


def _min_interatomic_distance(atoms: Atoms) -> float:
    """Compute shortest non-zero periodic interatomic distance in Angstrom."""
    dmat = atoms.get_all_distances(mic=True)
    np.fill_diagonal(dmat, np.inf)
    # Also consider periodic self-image distances for 1-atom cells
    cell_norms = np.linalg.norm(atoms.get_cell().array, axis=1)
    min_pair = float(np.min(dmat)) if dmat.size > 0 else float(np.min(cell_norms))
    return min(min_pair, float(np.min(cell_norms)))


def _max_cell_strain_pct(initial: Atoms, final: Atoms) -> float:
    """Maximum percentage change across cell lengths (a, b, c) and volume^(1/3)."""
    l0 = np.array(initial.cell.lengths(), dtype=float)
    l1 = np.array(final.cell.lengths(), dtype=float)
    len_strain = np.max(np.abs(l1 - l0) / np.maximum(l0, 1e-8)) * 100.0
    v0 = max(abs(initial.get_volume()), 1e-8)
    v1 = max(abs(final.get_volume()), 1e-8)
    vol_lin_strain = abs((v1 / v0) ** (1.0 / 3.0) - 1.0) * 100.0
    return float(max(len_strain, vol_lin_strain))


def _ase_to_phonopy_atoms(atoms: Atoms):
    from phonopy.structure.atoms import PhonopyAtoms

    return PhonopyAtoms(
        symbols=atoms.get_chemical_symbols(),
        cell=atoms.get_cell().array.copy(),
        scaled_positions=atoms.get_scaled_positions().copy(),
    )


def _phonopy_to_ase_atoms(ph_atoms) -> Atoms:
    return Atoms(
        symbols=ph_atoms.symbols,
        cell=ph_atoms.cell.copy(),
        scaled_positions=ph_atoms.scaled_positions.copy(),
        pbc=True,
    )


def _compute_forces_for_supercells(supercells, calc) -> np.ndarray:
    """Evaluate MatterSim forces (eV/A) on a list of PhonopyAtoms supercells."""
    forces_list = []
    for sc in supercells:
        if sc is None:
            forces_list.append(None)
            continue
        ase_sc = _phonopy_to_ase_atoms(sc)
        ase_sc.calc = calc
        f = np.array(ase_sc.get_forces(), dtype=float)
        # Subtract tiny residual drift so translational invariance holds cleanly
        f -= np.mean(f, axis=0, keepdims=True)
        forces_list.append(f)
    return forces_list


def _harmonic_phonons_on_mesh(atoms: Atoms, calc, supercell_diag: list[int], mesh: list[int]):
    """Run Phonopy harmonic force constants and return (frequencies_THz, weights)."""
    from phonopy import Phonopy

    ph = Phonopy(
        _ase_to_phonopy_atoms(atoms),
        supercell_matrix=np.diag(supercell_diag),
        primitive_matrix="P",
    )
    ph.generate_displacements(distance=0.02)
    scells = ph.supercells_with_displacements
    forces = _compute_forces_for_supercells(scells, calc)
    ph.forces = forces
    ph.produce_force_constants()
    ph.symmetrize_force_constants()
    ph.run_mesh(mesh, with_eigenvectors=False, is_gamma_center=True)
    m = ph.get_mesh_dict()
    return np.array(m["frequencies"], dtype=float), np.array(m["weights"], dtype=float)


def _slack_kappa_300k(
    atoms: Atoms,
    freqs_0: np.ndarray,
    freqs_minus: np.ndarray,
    freqs_plus: np.ndarray,
    weights: np.ndarray,
    vol_eps: float = 0.01,
    temperature: float = 300.0,
) -> dict[str, float]:
    """Compute acoustic Debye temperature, QHA Gruneisen parameter, and Slack kappa_L(300 K)."""
    # Acoustic branches are the 3 lowest branches at each q-point
    w_norm = weights / np.sum(weights)
    ac_0 = freqs_0[:, :3]
    ac_m = freqs_minus[:, :3]
    ac_p = freqs_plus[:, :3]

    # Mask out Gamma (omega ~ 0) and any tiny numerical imaginary modes
    valid = ac_0 > 0.15
    if not np.any(valid):
        return {
            "debye_T_K": 0.0,
            "gruneisen_gamma": float("nan"),
            "kappa_slack_300K_WmK": float("nan"),
        }

    # Acoustic Debye temperature from 2nd moment of acoustic spectrum:
    # For a Debye sphere, <omega^2> = (3/5) * omega_D^2 => omega_D = sqrt(5/3 * <omega^2>)
    w_grid = np.broadcast_to(w_norm[:, None], ac_0.shape)
    omega_sq_mean = float(np.sum(w_grid[valid] * (ac_0[valid] ** 2)) / np.sum(w_grid[valid]))
    freq_debye_THz = math.sqrt((5.0 / 3.0) * max(omega_sq_mean, 1e-8))
    theta_a = (_HBAR_JS * _THZ_TO_RADS * freq_debye_THz) / _KB_JK

    # Mode Gruneisen parameter: gamma = -(V / omega) * d(omega)/dV
    # With isotropic linear scaling (1 +/- eps), dV / V = (1+eps)^3 - (1-eps)^3
    dv_over_v = (1.0 + vol_eps) ** 3 - (1.0 - vol_eps) ** 3
    # Exclude ultra-soft modes (< 0.4 THz) from Gruneisen derivative to avoid 1/omega numerical blow-up
    valid_g = ac_0 > 0.40
    if not np.any(valid_g):
        valid_g = valid
    gamma_modes = -(ac_p[valid_g] - ac_m[valid_g]) / (ac_0[valid_g] * dv_over_v)
    gamma_modes = np.clip(gamma_modes, -4.0, 4.0)
    gamma_rms = math.sqrt(float(np.sum(w_grid[valid_g] * (gamma_modes ** 2)) / np.sum(w_grid[valid_g])))
    gamma_eff = max(gamma_rms, 0.50)

    denom_corr = max(1.0 - 0.514 / gamma_eff + 0.228 / (gamma_eff ** 2), 0.35)
    A_slack = 3.04e-6 / denom_corr
    n_atoms = len(atoms)
    m_bar = float(np.mean(atoms.get_masses()))
    delta_A = (abs(atoms.get_volume()) / n_atoms) ** (1.0 / 3.0)
    kappa_slack = (A_slack * m_bar * (theta_a ** 3) * delta_A) / (
        (gamma_eff ** 2) * (n_atoms ** (2.0 / 3.0)) * temperature
    )
    return {
        "debye_T_K": round(theta_a, 2),
        "gruneisen_gamma": round(gamma_eff, 4),
        "kappa_slack_300K_WmK": round(float(kappa_slack), 4),
    }


def _perpendicular_heights(atoms: Atoms) -> np.ndarray:
    """True perpendicular lattice heights h_i = V / |a_j x a_k| (critical for 60-deg primitive cells)."""
    cell = atoms.get_cell().array
    vol = abs(float(np.linalg.det(cell)))
    heights = []
    for i in range(3):
        j, k = (i + 1) % 3, (i + 2) % 3
        area = float(np.linalg.norm(np.cross(cell[j], cell[k])))
        heights.append(vol / max(area, 1e-8))
    return np.array(heights, dtype=float)


class MatterSimKappaLEvaluator(BaseHTSEvaluator):
    EVALUATOR_VERSION = "1.1.0-mattersim-phono3py-asr"
    SUPPORTED_METRICS = frozenset({"kappa_L_300K_WmK"})

    def _choose_supercell_and_mesh(self, atoms: Atoms) -> tuple[list[int], list[int], list[int], list[int]]:
        """Choose perpendicular-height-aware supercell matrices and q-meshes for Phonopy & Phono3py."""
        heights = _perpendicular_heights(atoms)
        # Ensure perpendicular periodic distance >= 11 A for FC2 (avoids 60-deg primitive self-image artifacts)
        sc2 = [max(2, min(4, int(math.ceil(11.0 / max(h, 1e-3))))) for h in heights]
        sc3 = [max(2, min(3, int(math.ceil(9.5 / max(h, 1e-3))))) for h in heights]
        if len(atoms) >= 4:
            sc2 = [max(2, min(3, int(math.ceil(9.5 / max(h, 1e-3))))) for h in heights]
            sc3 = [2, 2, 2]
        mesh_t1 = [11, 11, 11] if len(atoms) <= 2 else [9, 9, 7]
        mesh_t2 = [13, 13, 13] if len(atoms) <= 2 else [11, 11, 9]
        return sc2, sc3, mesh_t1, mesh_t2

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        calc = _get_mattersim_calculator()

        initial = atoms.copy()
        dmin_init = _min_interatomic_distance(initial)

        relaxed = atoms.copy()
        relaxed.calc = calc
        opt = BFGS(FrechetCellFilter(relaxed), logfile=None)
        converged = bool(opt.run(fmax=0.001, steps=200))

        dmin_final = _min_interatomic_distance(relaxed)
        min_dmin_ratio = float(dmin_final / max(dmin_init, 1e-8))
        max_strain_pct = _max_cell_strain_pct(initial, relaxed)

        sc2, _, mesh_t1, _ = self._choose_supercell_and_mesh(relaxed)
        vol_eps = 0.01

        freqs_0, weights = _harmonic_phonons_on_mesh(relaxed, calc, sc2, mesh_t1)
        min_phonon_freq = float(np.min(freqs_0))

        atoms_m = relaxed.copy()
        atoms_m.set_cell(relaxed.get_cell() * (1.0 - vol_eps), scale_atoms=True)
        freqs_m, _ = _harmonic_phonons_on_mesh(atoms_m, calc, sc2, mesh_t1)

        atoms_p = relaxed.copy()
        atoms_p.set_cell(relaxed.get_cell() * (1.0 + vol_eps), scale_atoms=True)
        freqs_p, _ = _harmonic_phonons_on_mesh(atoms_p, calc, sc2, mesh_t1)

        slack = _slack_kappa_300k(relaxed, freqs_0, freqs_m, freqs_p, weights, vol_eps=vol_eps, temperature=300.0)
        kappa_slack = slack["kappa_slack_300K_WmK"]
        ok = converged and math.isfinite(kappa_slack) and kappa_slack > 0.0

        pos_thr = float(self.recipe["funnel"].get("positive_threshold", 5.0))
        min_freq_gate = float((self.recipe.get("qa_gates") or {}).get("min_phonon_freq_THz", -0.5))
        pass_tier1 = bool(ok and (kappa_slack < pos_thr * 3.0) and (min_phonon_freq > min_freq_gate))

        return {
            "status": "OK" if ok else "ERROR",
            "converged": ok,
            "tier1_score": kappa_slack,
            "pass_tier1": pass_tier1,
            "min_dmin_ratio": round(min_dmin_ratio, 4),
            "max_strain_pct": round(max_strain_pct, 4),
            "relaxed_atoms": relaxed,
            "diagnostics": {
                "debye_T_K": slack["debye_T_K"],
                "gruneisen_gamma": slack["gruneisen_gamma"],
                "min_phonon_freq_THz": round(min_phonon_freq, 4),
                "fc2_supercell": sc2,
            },
        }

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        import phono3py

        scratch_dir.mkdir(parents=True, exist_ok=True)
        calc = _get_mattersim_calculator()

        relaxed = tier1_result.get("relaxed_atoms")
        if relaxed is None:
            relaxed = atoms.copy()
            relaxed.calc = calc
            BFGS(FrechetCellFilter(relaxed), logfile=None).run(fmax=0.001, steps=200)

        sc2, sc3, _, mesh_t2 = self._choose_supercell_and_mesh(relaxed)
        p3_atoms = _ase_to_phonopy_atoms(relaxed)

        ph3 = phono3py.Phono3py(
            p3_atoms,
            supercell_matrix=np.diag(sc3),
            phonon_supercell_matrix=np.diag(sc2),
            primitive_matrix="P",
        )
        ph3.generate_displacements(distance=0.03, cutoff_pair_distance=5.5)

        scells_fc3 = ph3.supercells_with_displacements
        forces_fc3 = _compute_forces_for_supercells(scells_fc3, calc)
        n_sc3 = len(ph3.supercell)
        fc3_array = np.array(
            [f if f is not None else np.zeros((n_sc3, 3), dtype=float) for f in forces_fc3],
            dtype=float,
        )
        ph3.forces = fc3_array
        ph3.produce_fc3()
        ph3.symmetrize_fc3()

        scells_fc2 = ph3.phonon_supercells_with_displacements
        forces_fc2 = _compute_forces_for_supercells(scells_fc2, calc)
        ph3.phonon_forces = np.array(forces_fc2, dtype=float)
        ph3.produce_fc2()
        ph3.symmetrize_fc2()

        ph3.mesh_numbers = mesh_t2
        ph3.init_phph_interaction()
        ph3.run_thermal_conductivity(temperatures=[300.0], is_isotope=True)

        kappa_tensor = np.array(ph3.thermal_conductivity.kappa, dtype=float)
        k6 = kappa_tensor[0, 0, :]
        k_diag = k6[:3]
        kappa_iso = float(np.mean(k_diag))
        k_min = max(float(np.min(k_diag)), 1e-6)
        anisotropy = float(np.max(k_diag) / k_min)

        ok = math.isfinite(kappa_iso) and kappa_iso > 0.0
        label = self.classify(kappa_iso) if ok else "error"

        t1_diag = dict(tier1_result.get("diagnostics") or {})
        t1_diag.update(
            {
                "kappa_xx_WmK": round(float(k_diag[0]), 4),
                "kappa_yy_WmK": round(float(k_diag[1]), 4),
                "kappa_zz_WmK": round(float(k_diag[2]), 4),
                "anisotropy_ratio": round(anisotropy, 4),
                "fc3_supercell": sc3,
                "fc3_n_displacements": int(sum(1 for s in scells_fc3 if s is not None)),
                "bte_mesh": mesh_t2,
            }
        )

        return {
            "status": "OK" if ok else "ERROR",
            "converged": ok,
            "target_value": round(kappa_iso, 4) if ok else None,
            "kappa_L_300K_WmK": round(kappa_iso, 4) if ok else None,
            "label": label,
            "min_dmin_ratio": tier1_result.get("min_dmin_ratio"),
            "max_strain_pct": tier1_result.get("max_strain_pct"),
            "diagnostics": t1_diag,
        }
