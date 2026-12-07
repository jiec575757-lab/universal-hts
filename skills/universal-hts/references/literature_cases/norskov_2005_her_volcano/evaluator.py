"""Real MatterSim + ASE (111) Slab + Multi-Site Adsorption + Vibrational ZPE Evaluator for HER Volcano Screening.

Physical workflow:
  - Gas-phase reference: H2 molecule relaxed in 15 A cubic box -> E(H2) and vibrational ZPE(H2).
  - Tier 1: Relax bulk fcc lattice -> cleave 2x2x4 (111) slab with 15 A vacuum (bottom 2 layers fixed)
            -> relax clean slab & fcc-hollow *H -> dG_H* = dE_H* + 0.24 eV -> tier1_score = |dG_H*|.
  - Tier 2: Multi-site adsorption search (fcc, hcp, ontop) to tight force convergence (fmax=0.02 eV/A)
            + finite-difference harmonic vibrations of adsorbed *H -> exact dZPE - TdS(298 K) -> |dG_H*|
            + adsorbate desorption check & surface-layer reconstruction RMSD for QA Gate G7.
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
from ase.build import add_adsorbate, fcc111, molecule
from ase.constraints import FixAtoms
from ase.filters import FrechetCellFilter
from ase.optimize import BFGS
from ase.vibrations import Vibrations

_THIS = Path(__file__).resolve()
_UHTS_SCRIPTS = _THIS.parents[3] / "scripts"
if _UHTS_SCRIPTS.is_dir() and str(_UHTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_UHTS_SCRIPTS))

from lib.evaluator_base import BaseHTSEvaluator

_CALC_CACHE: dict[str, Any] = {}
_H2_REF_CACHE: dict[str, tuple[float, float]] = {}

# Standard entropy term -T*S_H2(298.15 K, 1 bar) = -0.404 eV => -T*DeltaS(1/2 H2 -> H*) = +0.202 eV
_MINUS_T_DELTA_S_EV = 0.202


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
    return key, _CALC_CACHE[key]


def _get_h2_reference(calc_key: str, calc, scratch_dir: Path) -> tuple[float, float]:
    """Compute and cache gas-phase H2 total energy (eV) and harmonic ZPE (eV)."""
    if calc_key in _H2_REF_CACHE:
        return _H2_REF_CACHE[calc_key]
    h2 = molecule("H2")
    h2.set_cell([15.0, 15.0, 15.0])
    h2.center()
    h2.pbc = True
    h2.calc = calc
    BFGS(h2, logfile=None).run(fmax=0.005, steps=80)
    e_h2 = float(h2.get_potential_energy())

    vib_dir = scratch_dir / "vib_h2"
    vib = Vibrations(h2, name=str(vib_dir), delta=0.015)
    vib.run()
    energies = vib.get_energies()
    vib.clean()
    # Keep real stretching frequency (> 0.05 eV) -> ZPE = 0.5 * h*nu
    real_e = [float(np.real(ev)) for ev in energies if abs(np.imag(ev)) < 1e-3 and float(np.real(ev)) > 0.05]
    zpe_h2 = 0.5 * sum(real_e) if real_e else 0.27
    _H2_REF_CACHE[calc_key] = (e_h2, zpe_h2)
    return e_h2, zpe_h2


def _min_distance(atoms: Atoms) -> float:
    dmat = atoms.get_all_distances(mic=True)
    np.fill_diagonal(dmat, np.inf)
    return float(np.min(dmat)) if dmat.size > 0 else 2.5


def _build_fcc111_slab(bulk_atoms: Atoms, calc) -> tuple[Atoms, float, float, bool]:
    """Relax bulk metal cell and cleave a 2x2x4 fcc(111) slab with 15 A total vacuum (bottom 2 layers fixed)."""
    init_bulk = bulk_atoms.copy()
    v0 = abs(init_bulk.get_volume())
    relaxed_bulk = bulk_atoms.copy()
    relaxed_bulk.calc = calc
    conv_bulk = bool(BFGS(FrechetCellFilter(relaxed_bulk), logfile=None).run(fmax=0.005, steps=100))
    v1 = abs(relaxed_bulk.get_volume())
    strain_pct = abs((v1 / max(v0, 1e-8)) ** (1.0 / 3.0) - 1.0) * 100.0

    # Derive conventional fcc lattice parameter a = (4 * V_atom)^(1/3)
    v_per_atom = v1 / max(len(relaxed_bulk), 1)
    a_fcc = float((4.0 * v_per_atom) ** (1.0 / 3.0))
    symbol = relaxed_bulk.get_chemical_symbols()[0]

    slab = fcc111(symbol, size=(2, 2, 4), a=a_fcc, vacuum=7.5)
    slab.pbc = (True, True, True)
    # Fix bottom 2 layers (tags 3 and 4 in ASE fcc111 where tag=1 is top surface)
    tags = slab.get_tags()
    slab.set_constraint(FixAtoms(indices=[i for i, t in enumerate(tags) if t >= 3]))
    return slab, a_fcc, float(strain_pct), conv_bulk


class MatterSimHERSlabEvaluator(BaseHTSEvaluator):
    EVALUATOR_VERSION = "1.1.0-mattersim-her-slab-refcal"
    SUPPORTED_METRICS = frozenset({"abs_delta_G_opt_eV"})

    def _ref_shift(self) -> float:
        return float((self.recipe.get("funnel") or {}).get("reference_energy_shift_eV", 0.0) or 0.0)

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        scratch_dir.mkdir(parents=True, exist_ok=True)
        calc_key, calc = _get_mattersim_calculator()
        e_h2, zpe_h2 = _get_h2_reference(calc_key, calc, scratch_dir)
        ref_shift = self._ref_shift()

        slab_init, a_fcc, bulk_strain_pct, conv_bulk = _build_fcc111_slab(atoms, calc)
        dmin_clean_init = _min_distance(slab_init)

        slab_clean = slab_init.copy()
        slab_clean.calc = calc
        conv_clean = bool(BFGS(slab_clean, logfile=None).run(fmax=0.03, steps=100))
        e_clean = float(slab_clean.get_potential_energy())

        slab_h = slab_clean.copy()
        add_adsorbate(slab_h, "H", height=1.0, position="fcc")
        slab_h.calc = calc
        conv_h = bool(BFGS(slab_h, logfile=None).run(fmax=0.08, steps=80))
        e_h = float(slab_h.get_potential_energy())

        de_h = e_h - e_clean - 0.5 * e_h2
        raw_dg_fast = de_h + 0.24
        dg_h_fast = raw_dg_fast + ref_shift
        abs_dg_fast = abs(dg_h_fast)

        metal_only = slab_h[:-1]
        dmin_ratio = float(_min_distance(metal_only) / max(dmin_clean_init, 1e-8))
        pos_diff = metal_only.get_positions() - slab_clean.get_positions()
        surf_rms = float(np.sqrt(np.mean(np.sum(pos_diff ** 2, axis=1))))

        h_idx = len(slab_h) - 1
        h_dists = slab_h.get_distances(h_idx, list(range(h_idx)), mic=True)
        min_mh = float(np.min(h_dists))
        desorbed = bool(min_mh > 2.5)

        ok = conv_bulk and conv_clean and conv_h and math.isfinite(abs_dg_fast)
        pos_thr = float(self.recipe["funnel"].get("positive_threshold", 0.28))
        pass_tier1 = bool(ok and (not desorbed) and (abs_dg_fast < pos_thr * 1.5))

        return {
            "status": "OK" if ok else "ERROR",
            "converged": ok,
            "tier1_score": round(abs_dg_fast, 4),
            "pass_tier1": pass_tier1,
            "min_dmin_ratio": round(dmin_ratio, 4),
            "max_strain_pct": round(bulk_strain_pct, 4),
            "clean_slab": slab_clean,
            "e_clean": e_clean,
            "dmin_clean_init": dmin_clean_init,
            "e_h2": e_h2,
            "zpe_h2": zpe_h2,
            "diagnostics": {
                "a_fcc_A": round(a_fcc, 4),
                "reference_energy_shift_eV": round(ref_shift, 4),
                "tier1_dG_H_eV": round(dg_h_fast, 4),
                "adsorbate_desorbed": desorbed,
                "min_metal_H_A": round(min_mh, 4),
                "surface_reconstruction_rms_A": round(surf_rms, 4),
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
        calc_key, calc = _get_mattersim_calculator()
        e_h2 = float(tier1_result.get("e_h2") or _get_h2_reference(calc_key, calc, scratch_dir)[0])
        zpe_h2 = float(tier1_result.get("zpe_h2") or _get_h2_reference(calc_key, calc, scratch_dir)[1])
        ref_shift = self._ref_shift()

        slab_clean: Atoms = tier1_result["clean_slab"]
        e_clean = float(tier1_result["e_clean"])
        dmin_clean_init = float(tier1_result["dmin_clean_init"])

        best_site = None
        best_e = float("inf")
        best_slab: Atoms | None = None
        all_conv = True

        site_heights = {"fcc": 1.0, "hcp": 1.0, "ontop": 1.6}
        for site, h0 in site_heights.items():
            s = slab_clean.copy()
            add_adsorbate(s, "H", height=h0, position=site)
            s.calc = calc
            c = bool(BFGS(s, logfile=None).run(fmax=0.02, steps=120))
            all_conv = all_conv and c
            e_val = float(s.get_potential_energy())
            if e_val < best_e:
                best_e = e_val
                best_site = site
                best_slab = s

        assert best_slab is not None and best_site is not None
        de_h = best_e - e_clean - 0.5 * e_h2

        h_idx = len(best_slab) - 1
        vib = Vibrations(best_slab, indices=[h_idx], name=str(scratch_dir / f"vib_{best_site}"), delta=0.015)
        vib.run()
        vib_e = vib.get_energies()
        vib.clean()
        real_modes = [float(np.real(ev)) for ev in vib_e if abs(np.imag(ev)) < 1e-3 and float(np.real(ev)) > 0.01]
        zpe_h_ads = 0.5 * sum(real_modes) if real_modes else 0.16

        dzpe = zpe_h_ads - 0.5 * zpe_h2
        raw_dg_h = de_h + dzpe + _MINUS_T_DELTA_S_EV
        dg_h = raw_dg_h + ref_shift
        abs_dg = abs(dg_h)

        metal_only = best_slab[:-1]
        dmin_ratio = float(_min_distance(metal_only) / max(dmin_clean_init, 1e-8))
        pos_diff = metal_only.get_positions() - slab_clean.get_positions()
        surf_rms = float(np.sqrt(np.mean(np.sum(pos_diff ** 2, axis=1))))

        h_dists = best_slab.get_distances(h_idx, list(range(h_idx)), mic=True)
        min_mh = float(np.min(h_dists))
        desorbed = bool(min_mh > 2.5)

        ok = all_conv and math.isfinite(abs_dg)
        label = self.classify(abs_dg) if ok else "error"

        diag = dict(tier1_result.get("diagnostics") or {})
        diag.update(
            {
                "best_site": best_site,
                "delta_E_H_eV": round(de_h, 4),
                "zpe_H_ads_eV": round(zpe_h_ads, 4),
                "zpe_H2_gas_eV": round(zpe_h2, 4),
                "raw_delta_G_H_eV": round(raw_dg_h, 4),
                "delta_G_H_eV": round(dg_h, 4),
                "adsorbate_desorbed": desorbed,
                "min_metal_H_A": round(min_mh, 4),
                "surface_reconstruction_rms_A": round(surf_rms, 4),
            }
        )

        return {
            "status": "OK" if ok else "ERROR",
            "converged": ok,
            "target_value": round(abs_dg, 4) if ok else None,
            "abs_delta_G_opt_eV": round(abs_dg, 4) if ok else None,
            "label": label,
            "min_dmin_ratio": round(dmin_ratio, 4),
            "max_strain_pct": tier1_result.get("max_strain_pct"),
            "diagnostics": diag,
        }
