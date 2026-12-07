"""Real MatterSim + ASE Multi-Temperature NVT-MD Li-Ion Diffusion & Host-Melting-Guard Evaluator.

Physical workflow (Kahle et al., EES 2020 / Sendek et al., EES 2017):
  - Relax bulk cell (MatterSim-5M), build a supercell (~32-64 atoms, min height >= 8 A), and seed a
    single neutral Li vacancy (~2-5%) for fair vacancy-assisted migration probing across ordered crystals.
  - Tier 1 (fast proxy): Single-temperature 1000 K Langevin NVT-MD -> unwrapped Li MSD(t) ->
    diffusivity D_Li(1000 K) -> effective activation barrier Ea_eff + host-framework RMSD check.
  - Tier 2 (multi-T Arrhenius): NVT-MD at 700 K, 900 K, 1100 K -> sliding-window unwrapped MSD slope ->
    Arrhenius fit ln(D) = ln(D0) - Ea/(kB*T) (with Kahle-style no-diffusion lower bound when MSD stays
    in the thermal-vibration floor) + Nernst-Einstein room-T conductivity sigma_300K + host-sublattice
    maximum RMSD (triggers QA Gate G8_HOST_FRAMEWORK_STABILITY if host framework melts!).
"""
from __future__ import annotations

import math
import os
import sys
import warnings
from pathlib import Path
from typing import Any

import numpy as np
from ase import Atoms, units
from ase.filters import FrechetCellFilter
from ase.md.langevin import Langevin
from ase.md.velocitydistribution import MaxwellBoltzmannDistribution, Stationary
from ase.optimize import BFGS

_THIS = Path(__file__).resolve()
_UHTS_SCRIPTS = _THIS.parents[3] / "scripts"
if _UHTS_SCRIPTS.is_dir() and str(_UHTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_UHTS_SCRIPTS))

from lib.evaluator_base import BaseHTSEvaluator

_CALC_CACHE: dict[str, Any] = {}

_KB_EV_K = 8.617333262e-5
_E_CHARGE_C = 1.602176634e-19
_KB_J_K = 1.380649e-23
# Attempt diffusivity D_attempt = (1/6) * a^2 * nu_0 with a = 2.5 A, nu_0 = 1e13 s^-1 -> ~1.04e-3 cm^2/s
_D_ATTEMPT_CM2_S = (1.0 / 6.0) * ((2.5e-8) ** 2) * 1.0e13
# Minimum physically resolved diffusivity above thermal vibration floor in short MD
_D_FLOOR_CM2_S = 2.0e-7


def _get_mattersim_calculator():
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


def _min_distance(atoms: Atoms) -> float:
    dmat = atoms.get_all_distances(mic=True)
    np.fill_diagonal(dmat, np.inf)
    return float(np.min(dmat)) if dmat.size > 0 else 2.5


def _perpendicular_heights(atoms: Atoms) -> np.ndarray:
    cell = atoms.get_cell().array
    vol = abs(float(np.linalg.det(cell)))
    heights = []
    for i in range(3):
        j, k = (i + 1) % 3, (i + 2) % 3
        area = float(np.linalg.norm(np.cross(cell[j], cell[k])))
        heights.append(vol / max(area, 1e-8))
    return np.array(heights, dtype=float)


def _make_vacancy_supercell(relaxed: Atoms) -> Atoms:
    """Build a compact ~24-64 atom supercell (heights >= 7.5 A) and seed 1 Li vacancy."""
    heights = _perpendicular_heights(relaxed)
    reps = [max(1, min(3, int(math.ceil(7.5 / max(h, 1e-3))))) for h in heights]
    # Keep supercell <= 64 atoms for fast GPU MD
    while len(relaxed) * reps[0] * reps[1] * reps[2] > 64 and max(reps) > 1:
        idx = int(np.argmax(reps))
        reps[idx] -= 1
    sc = relaxed.repeat(tuple(reps))
    li_indices = [i for i, s in enumerate(sc.get_chemical_symbols()) if s == "Li"]
    if len(li_indices) >= 4:
        # Remove 1 Li atom to provide a uniform vacancy concentration for fair migration-barrier probing
        del sc[li_indices[0]]
    return sc


def _run_nvt_md_msd(
    base_supercell: Atoms,
    calc,
    temperature_K: float,
    total_steps: int,
    equil_steps: int,
    timestep_fs: float = 2.0,
    sample_interval: int = 5,
    seed: int = 42,
) -> dict[str, float]:
    """Run Langevin NVT-MD and compute unwrapped Li MSD, diffusivity D (cm^2/s), and host RMSD (A)."""
    atoms = base_supercell.copy()
    atoms.calc = calc
    rng = np.random.default_rng(seed + int(temperature_K))
    MaxwellBoltzmannDistribution(atoms, temperature_K=temperature_K, rng=rng)
    Stationary(atoms)

    dyn = Langevin(
        atoms,
        timestep=timestep_fs * units.fs,
        temperature_K=temperature_K,
        friction=0.02 / units.fs,
        rng=rng,
    )

    syms = atoms.get_chemical_symbols()
    li_idx = np.array([i for i, s in enumerate(syms) if s == "Li"], dtype=int)
    host_idx = np.array([i for i, s in enumerate(syms) if s != "Li"], dtype=int)

    cell = atoms.get_cell().array
    inv_cell = np.linalg.inv(cell)

    prev_frac = atoms.get_scaled_positions().copy()
    unwrapped_frac = prev_frac.copy()
    traj_cart: list[np.ndarray] = []
    min_dmin_md = float("inf")

    for step in range(1, total_steps + 1):
        dyn.run(1)
        cur_frac = atoms.get_scaled_positions()
        df = cur_frac - prev_frac
        df -= np.round(df)
        unwrapped_frac = unwrapped_frac + df
        prev_frac = cur_frac.copy()

        if step >= equil_steps and ((step - equil_steps) % sample_interval == 0):
            cart = unwrapped_frac @ cell
            # Drift-correct center of mass using the host sublattice so global translation never inflates MSD
            if len(host_idx) > 0:
                host_com = np.mean(cart[host_idx], axis=0, keepdims=True)
                cart = cart - host_com
            traj_cart.append(cart)
            if len(traj_cart) % 10 == 1:
                min_dmin_md = min(min_dmin_md, _min_distance(atoms))

    frames = np.asarray(traj_cart, dtype=float)  # (n_frames, n_atoms, 3)
    n_frames = len(frames)
    dt_ps = (timestep_fs * sample_interval) * 1.0e-3

    # Sliding-window MSD over lags from 1 to n_frames // 2
    max_lag = max(2, n_frames // 2)
    lags = np.arange(1, max_lag + 1, dtype=int)
    t_lags_ps = lags * dt_ps
    msd_li = np.zeros(len(lags), dtype=float)
    msd_host = np.zeros(len(lags), dtype=float)

    for k, lag in enumerate(lags):
        disp = frames[lag:] - frames[:-lag]  # (n_frames - lag, n_atoms, 3)
        sq = np.sum(disp ** 2, axis=-1)
        msd_li[k] = float(np.mean(sq[:, li_idx])) if len(li_idx) > 0 else 0.0
        msd_host[k] = float(np.mean(sq[:, host_idx])) if len(host_idx) > 0 else 0.0

    # Fit linear slope in the second half of the lag window (ballistic -> diffusive regime)
    i0 = max(1, len(lags) // 3)
    slope_A2_per_ps, _ = np.polyfit(t_lags_ps[i0:], msd_li[i0:], 1)
    # Convert A^2/ps -> cm^2/s: 1 A^2/ps = 1e-16 cm^2 / 1e-12 s = 1e-4 cm^2/s; D = slope / 6
    d_raw_cm2_s = max(float(slope_A2_per_ps), 0.0) * 1.0e-4 / 6.0

    li_final_msd = float(msd_li[-1])
    host_max_rmsd = math.sqrt(max(float(np.max(msd_host)), 0.0))
    # Require Li MSD to exceed a 0.65 A^2 thermal-vibration threshold to claim resolved diffusive transport
    diffusive = bool(li_final_msd >= 0.65 and d_raw_cm2_s > _D_FLOOR_CM2_S)
    d_eff = d_raw_cm2_s if diffusive else _D_FLOOR_CM2_S

    return {
        "T_K": float(temperature_K),
        "D_cm2_s": float(d_eff),
        "D_raw_cm2_s": float(d_raw_cm2_s),
        "li_msd_end_A2": round(li_final_msd, 4),
        "host_rmsd_A": round(host_max_rmsd, 4),
        "diffusive": diffusive,
        "min_dmin_md_A": float(min_dmin_md),
    }


def _effective_ea_from_single_t(d_cm2_s: float, temperature_K: float) -> float:
    """Single-temperature Arrhenius effective barrier estimate Ea = -kB*T*ln(D / D_attempt)."""
    ratio = min(max(d_cm2_s / _D_ATTEMPT_CM2_S, 1e-9), 0.95)
    return float(max(0.05, -_KB_EV_K * temperature_K * math.log(ratio)))


def _nernst_einstein_sigma_mScm(d_300k_cm2_s: float, n_li: int, volume_A3: float, T_K: float = 300.0) -> float:
    """Room-temperature ionic conductivity sigma (mS/cm) from Nernst-Einstein relation."""
    n_conc_m3 = n_li / (volume_A3 * 1.0e-30)
    d_m2_s = d_300k_cm2_s * 1.0e-4
    sigma_S_m = (n_conc_m3 * (_E_CHARGE_C ** 2) * d_m2_s) / (_KB_J_K * T_K)
    # 1 S/m = 10 mS/cm
    return float(sigma_S_m * 10.0)


class MatterSimLiDiffusionEvaluator(BaseHTSEvaluator):
    EVALUATOR_VERSION = "1.0.0-mattersim-nvt-md"
    SUPPORTED_METRICS = frozenset({"migration_barrier_eV"})

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        calc = _get_mattersim_calculator()

        init = atoms.copy()
        dmin_init = _min_distance(init)
        v0 = abs(init.get_volume())

        relaxed = atoms.copy()
        relaxed.calc = calc
        conv_rel = bool(BFGS(FrechetCellFilter(relaxed), logfile=None).run(fmax=0.01, steps=150))
        v1 = abs(relaxed.get_volume())
        strain_pct = abs((v1 / max(v0, 1e-8)) ** (1.0 / 3.0) - 1.0) * 100.0

        sc = _make_vacancy_supercell(relaxed)
        # Fast Tier-1 screening: 1000 K NVT-MD for 1.6 ps (800 steps x 2 fs; first 200 steps equil)
        md1000 = _run_nvt_md_msd(sc, calc, temperature_K=1000.0, total_steps=800, equil_steps=200)
        ea_t1 = _effective_ea_from_single_t(md1000["D_cm2_s"], 1000.0)

        dmin_ratio = float(md1000["min_dmin_md_A"] / max(dmin_init, 1e-8))
        ok = conv_rel and math.isfinite(ea_t1)

        pos_thr = float(self.recipe["funnel"].get("positive_threshold", 0.50))
        max_host = float((self.recipe.get("qa_gates") or {}).get("max_host_rmsd_A", 1.50))
        pass_tier1 = bool(ok and (ea_t1 < pos_thr * 1.35) and (md1000["host_rmsd_A"] < max_host))

        return {
            "status": "OK" if ok else "ERROR",
            "converged": ok,
            "tier1_score": round(ea_t1, 4),
            "pass_tier1": pass_tier1,
            "min_dmin_ratio": round(dmin_ratio, 4),
            "max_strain_pct": round(float(strain_pct), 4),
            "vacancy_supercell": sc,
            "dmin_init": dmin_init,
            "diagnostics": {
                "supercell_natoms": len(sc),
                "D_1000K_cm2_s": float(f"{md1000['D_cm2_s']:.3e}"),
                "li_msd_1000K_A2": md1000["li_msd_end_A2"],
                "host_max_rmsd_A": md1000["host_rmsd_A"],
                "diffusive_1000K": md1000["diffusive"],
            },
        }

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        calc = _get_mattersim_calculator()

        sc: Atoms = tier1_result["vacancy_supercell"]
        dmin_init = float(tier1_result["dmin_init"])

        # Multi-temperature NVT-MD at 700, 900, 1100 K (2.4 ps each = 1200 steps x 2 fs; first 300 equil)
        temps = [700.0, 900.0, 1100.0]
        runs = [
            _run_nvt_md_msd(sc, calc, temperature_K=T, total_steps=1200, equil_steps=300, seed=100 + idx)
            for idx, T in enumerate(temps)
        ]

        host_max_rmsd = max(r["host_rmsd_A"] for r in runs)
        min_dmin_md = min(r["min_dmin_md_A"] for r in runs)
        dmin_ratio = float(min_dmin_md / max(dmin_init, 1e-8))

        diffusive_runs = [r for r in runs if r["diffusive"]]
        if len(diffusive_runs) >= 2:
            inv_kT = np.array([1.0 / (_KB_EV_K * r["T_K"]) for r in diffusive_runs], dtype=float)
            ln_D = np.array([math.log(r["D_cm2_s"]) for r in diffusive_runs], dtype=float)
            slope, intercept = np.polyfit(inv_kT, ln_D, 1)
            ea_arrh = float(-slope)
            # Guard against noisy negative/tiny slope on ultra-fast flat superionic curves
            if ea_arrh < 0.08 or ea_arrh > 1.8:
                ea_val = float(np.mean([_effective_ea_from_single_t(r["D_cm2_s"], r["T_K"]) for r in diffusive_runs]))
                fit_mode = "effective_multi_T_fallback"
                d_300k = _D_ATTEMPT_CM2_S * math.exp(-ea_val / (_KB_EV_K * 300.0))
            else:
                ea_val = ea_arrh
                fit_mode = "arrhenius_fit"
                d_300k = math.exp(intercept - ea_val / (_KB_EV_K * 300.0))
        elif len(diffusive_runs) == 1:
            r0 = diffusive_runs[0]
            ea_val = _effective_ea_from_single_t(r0["D_cm2_s"], r0["T_K"])
            fit_mode = "single_T_high_diffusive"
            d_300k = _D_ATTEMPT_CM2_S * math.exp(-ea_val / (_KB_EV_K * 300.0))
        else:
            # Kahle EES 2020 no-diffusion lower bound: crystal stayed in thermal vibration floor even at 1100 K
            ea_val = _effective_ea_from_single_t(_D_FLOOR_CM2_S, max(temps))
            fit_mode = "no_diffusion_lower_bound"
            d_300k = _D_ATTEMPT_CM2_S * math.exp(-ea_val / (_KB_EV_K * 300.0))

        n_li = sum(1 for s in sc.get_chemical_symbols() if s == "Li")
        sigma_300k = _nernst_einstein_sigma_mScm(d_300k, n_li=n_li, volume_A3=abs(sc.get_volume()), T_K=300.0)

        ok = math.isfinite(ea_val)
        label = self.classify(ea_val) if ok else "error"

        diag = dict(tier1_result.get("diagnostics") or {})
        diag.update(
            {
                "fit_mode": fit_mode,
                "n_diffusive_temps": len(diffusive_runs),
                "li_msd_1100K_A2": runs[-1]["li_msd_end_A2"],
                "host_max_rmsd_A": round(host_max_rmsd, 4),
                "sigma_300K_mScm": float(f"{sigma_300k:.3e}"),
            }
        )

        return {
            "status": "OK" if ok else "ERROR",
            "converged": ok,
            "target_value": round(ea_val, 4) if ok else None,
            "migration_barrier_eV": round(ea_val, 4) if ok else None,
            "label": label,
            "min_dmin_ratio": round(dmin_ratio, 4),
            "max_strain_pct": tier1_result.get("max_strain_pct"),
            "diagnostics": diag,
        }
