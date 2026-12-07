"""Universal VASP & Quantum ESPRESSO input builders, convergence checkers, and clean parsers."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from ase import Atoms
from ase.io import write


def choose_kmesh(atoms: Atoms, kppra_len: float = 24.0, k_min: int = 2, k_max: int = 8) -> list[int]:
    lengths = atoms.cell.lengths()
    return [max(k_min, min(k_max, int(round(kppra_len / max(float(l), 1e-3))))) for l in lengths]


def write_vasp_inputs(
    atoms: Atoms,
    run_dir: Path,
    encut: float = 520.0,
    ediff: float = 1e-6,
    nelm: int = 120,
    algo: str = "Normal",
    ispin: int = 1,
    icorelevel: int = 1,
    lorbit: int = 11,
    kppra_len: float = 24.0,
    extra_incar: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Write standardized VASP POSCAR, INCAR, and Gamma-centered KPOINTS."""
    run_dir.mkdir(parents=True, exist_ok=True)
    poscar_p = run_dir / "POSCAR"
    write(str(poscar_p), atoms, format="vasp", direct=True)

    incar_dict: dict[str, Any] = {
        "SYSTEM": f"uhts_{atoms.get_chemical_formula(mode='hill')}",
        "PREC": "Accurate",
        "ENCUT": encut,
        "EDIFF": f"{ediff:.1E}",
        "NELM": nelm,
        "ALGO": algo,
        "ISMEAR": 0,
        "SIGMA": 0.05,
        "ISYM": 0,
        "ISPIN": ispin,
        "ICORELEVEL": icorelevel,
        "LORBIT": lorbit,
        "LWAVE": ".FALSE.",
        "LCHARG": ".FALSE.",
    }
    if extra_incar:
        incar_dict.update(extra_incar)

    incar_p = run_dir / "INCAR"
    incar_p.write_text("\n".join(f"{k:12s} = {v}" for k, v in incar_dict.items()) + "\n", encoding="utf-8")

    km = choose_kmesh(atoms, kppra_len=kppra_len)
    kpts_p = run_dir / "KPOINTS"
    kpts_p.write_text(f"Automatic mesh\n0\nGamma\n{km[0]} {km[1]} {km[2]}\n0 0 0\n", encoding="utf-8")
    return {"POSCAR": poscar_p, "INCAR": incar_p, "KPOINTS": kpts_p}


def parse_vasp_output(run_dir: Path) -> dict[str, Any]:
    """Parse VASP electronic convergence, total energy, band gap, and optional ICORELEVEL=1 core mean."""
    outcar = run_dir / "OUTCAR"
    vasprun = run_dir / "vasprun.xml"

    converged = False
    conv_reason = "NO_OUTPUT"
    total_energy = None
    core_mean = None

    if outcar.is_file():
        txt = outcar.read_text(errors="ignore")
        if "aborting loop because EDIFF is reached" in txt:
            converged = True
            conv_reason = "OUTCAR_EDIFF_REACHED"
        else:
            conv_reason = "OUTCAR_NOT_CONVERGED"

        m_e = re.findall(r"free\s+energy\s+TOTEN\s*=\s*(-?\d+\.\d+)", txt)
        if m_e:
            total_energy = float(m_e[-1])

        marker = "the core state eigenenergies are"
        idx = txt.rfind(marker)
        if idx >= 0:
            deep_vals = []
            cur_vals: list[float] = []
            for line in txt[idx:].splitlines()[1:]:
                s = line.strip()
                if not s:
                    if cur_vals:
                        deep_vals.append(min(cur_vals))
                        cur_vals = []
                    if deep_vals:
                        break
                    continue
                if s.startswith(("----", "average", "E-fermi")):
                    break
                if re.match(r"^\d+-", s) and cur_vals:
                    deep_vals.append(min(cur_vals))
                    cur_vals = []
                for _, v in re.findall(r"([1-6][spdf])\s+(-?\d+\.\d+)", s):
                    cur_vals.append(float(v))
            if cur_vals:
                deep_vals.append(min(cur_vals))
            if deep_vals:
                core_mean = round(float(np.mean(deep_vals)), 6)

    gap_eV = None
    vbm_eV = None
    cbm_eV = None
    if vasprun.is_file():
        try:
            root = ET.parse(str(vasprun)).getroot()
            if not outcar.is_file():
                nelm = 60
                for el in root.findall(".//parameters//i[@name='NELM']"):
                    nelm = int(el.text.strip())
                    break
                calcs = root.findall(".//calculation")
                if calcs:
                    n_sc = len(calcs[-1].findall("scstep"))
                    converged = 0 < n_sc < nelm
                    conv_reason = f"VASPRUN_SCSTEPS_{n_sc}_NELM_{nelm}"
            occ, unocc = [], []
            for spin_set in root.findall(".//calculation/eigenvalues/array/set/set"):
                for kset in spin_set.findall("set"):
                    for r in kset.findall("r"):
                        parts = r.text.split()
                        e, f = float(parts[0]), float(parts[1])
                        (occ if f > 0.5 else unocc).append(e)
            if occ and unocc:
                vbm_eV = round(max(occ), 6)
                cbm_eV = round(min(unocc), 6)
                gap_eV = round(max(0.0, cbm_eV - vbm_eV), 6)
        except Exception as exc:
            converged = False
            conv_reason = f"VASPRUN_ERR:{exc}"

    return {
        "status": "OK" if converged else "UNCONVERGED",
        "converged": converged,
        "convergence_reason": conv_reason,
        "total_energy_eV": total_energy,
        "vbm_eV": vbm_eV,
        "cbm_eV": cbm_eV,
        "band_gap_eV": gap_eV,
        "core_deepest_mean_eV": core_mean,
    }


def write_qe_scf_input(
    atoms: Atoms,
    in_path: Path,
    pseudo_map: dict[str, str],
    pseudo_dir: str = "./pseudos",
    ecutwfc: float = 50.0,
    ecutrho: float = 200.0,
    kppra_len: float = 24.0,
) -> Path:
    """Write a clean Quantum ESPRESSO pw.x SCF input file."""
    in_path.parent.mkdir(parents=True, exist_ok=True)
    syms = atoms.get_chemical_symbols()
    uniq = list(dict.fromkeys(syms))
    masses = {el: atoms[syms.index(el)].mass for el in uniq}
    cell = atoms.cell.array
    frac = atoms.get_scaled_positions()
    km = choose_kmesh(atoms, kppra_len=kppra_len)

    lines = [
        "&CONTROL",
        "  calculation = 'scf'",
        "  prefix = 'uhts'",
        "  outdir = './tmp_out'",
        f"  pseudo_dir = '{pseudo_dir}'",
        "  disk_io = 'none'",
        "/",
        "&SYSTEM",
        "  ibrav = 0",
        f"  nat = {len(atoms)}",
        f"  ntyp = {len(uniq)}",
        f"  ecutwfc = {ecutwfc:.1f}",
        f"  ecutrho = {ecutrho:.1f}",
        "  occupations = 'smearing'",
        "  smearing = 'gaussian'",
        "  degauss = 0.005",
        "/",
        "&ELECTRONS",
        "  conv_thr = 1.0d-8",
        "  mixing_beta = 0.4",
        "/",
        "ATOMIC_SPECIES",
    ]
    for el in uniq:
        upf = pseudo_map.get(el, f"{el}.upf")
        lines.append(f"  {el:4s} {masses[el]:10.5f} {upf}")
    lines.append("CELL_PARAMETERS angstrom")
    for row in cell:
        lines.append(f"  {row[0]:16.10f} {row[1]:16.10f} {row[2]:16.10f}")
    lines.append("ATOMIC_POSITIONS crystal")
    for el, p in zip(syms, frac):
        lines.append(f"  {el:4s} {p[0]:14.10f} {p[1]:14.10f} {p[2]:14.10f}")
    lines.append("K_POINTS automatic")
    lines.append(f"  {km[0]} {km[1]} {km[2]} 0 0 0")
    in_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return in_path


def parse_qe_scf_output(out_path: Path) -> dict[str, Any]:
    """Parse Quantum ESPRESSO pw.x SCF convergence, total energy (eV), and HOMO/LUMO gap."""
    if not out_path.is_file():
        return {"status": "UNCONVERGED", "converged": False, "convergence_reason": "MISSING_FILE"}
    txt = out_path.read_text(errors="ignore")
    converged = ("convergence has been achieved" in txt) and ("JOB DONE." in txt)
    m_e = re.findall(r"!\s+total energy\s+=\s+(-?\d+\.\d+)\s+Ry", txt)
    tot_eV = round(float(m_e[-1]) * 13.605693122994, 6) if m_e else None

    gap_eV = None
    m_hl = re.search(r"highest occupied, lowest unoccupied level \(ev\):\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)", txt)
    if m_hl:
        vbm, cbm = float(m_hl.group(1)), float(m_hl.group(2))
        gap_eV = round(max(0.0, cbm - vbm), 6)

    return {
        "status": "OK" if converged else "UNCONVERGED",
        "converged": converged,
        "convergence_reason": "QE_CONVERGED" if converged else "QE_NOT_CONVERGED",
        "total_energy_eV": tot_eV,
        "band_gap_eV": gap_eV,
    }
