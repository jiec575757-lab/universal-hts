"""Stage 0: Universal crystal pool cleaning, spglib primitive reduction, and stoichiometry+geometry deduplication."""
from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import spglib
from ase import Atoms
from ase.io import read
from ase.neighborlist import neighbor_list

NONMETALS = {
    "H", "B", "C", "N", "O", "F", "Si", "P", "S", "Cl",
    "Ge", "As", "Se", "Br", "Sb", "Te", "I", "At",
}


def canonical_chemsys(symbols: list[str]) -> str:
    return "-".join(sorted(set(symbols)))


def canonical_stoichiometry_key(symbols: list[str]) -> tuple[tuple[str, int], ...]:
    """Exact primitive-cell stoichiometry tuple (distinguishes Si2O3 from Si3O2 unambiguously)."""
    counts = Counter(symbols)
    return tuple(sorted(counts.items()))


def sg_to_crystal_system(sg: int) -> str:
    if sg <= 2:
        return "Triclinic"
    if sg <= 15:
        return "Monoclinic"
    if sg <= 74:
        return "Orthorhombic"
    if sg <= 142:
        return "Tetragonal"
    if sg <= 167:
        return "Trigonal"
    if sg <= 194:
        return "Hexagonal"
    return "Cubic"


def standardize_primitive(atoms: Atoms, symprec: float = 1e-2) -> tuple[Atoms, int, str, str]:
    cell = (atoms.cell.array, atoms.get_scaled_positions(), atoms.get_atomic_numbers())
    ds = spglib.get_symmetry_dataset(cell, symprec=symprec)
    if ds is not None:
        sg_num = int(ds.number) if hasattr(ds, "number") else int(ds["number"])
        sg_sym = str(ds.international) if hasattr(ds, "international") else str(ds["international"])
    else:
        sg_num, sg_sym = 1, "P1"
    std = spglib.standardize_cell(cell, to_primitive=True, no_idealize=False, symprec=symprec)
    prim = Atoms(numbers=std[2], cell=std[0], scaled_positions=std[1], pbc=True) if std is not None else atoms.copy()
    return prim, sg_num, sg_sym, sg_to_crystal_system(sg_num)


def compute_structure_geometry_signature(prim: Atoms, cutoff: float = 5.5) -> dict[str, Any]:
    """Compute a rotation/translation/origin-invariant geometry signature for duplicate structure matching.

    Combines sorted primitive lattice parameters, volume per atom, and sorted per-species pair distances.
    """
    cellpar = prim.cell.cellpar()
    lengths_sorted = np.sort(cellpar[:3])
    angles_sorted = np.sort(cellpar[3:])
    vol_pa = float(prim.get_volume() / max(len(prim), 1))

    syms = prim.get_chemical_symbols()
    ii, jj, dd = neighbor_list("ijd", prim, cutoff=cutoff)
    pair_dists: dict[tuple[str, str], list[float]] = {}
    for i, j, d in zip(ii, jj, dd):
        if d <= 1e-5:
            continue
        pair = (syms[i], syms[j]) if syms[i] <= syms[j] else (syms[j], syms[i])
        pair_dists.setdefault(pair, []).append(float(d))

    # Keep sorted nearest distances (up to 16 per element pair) for compact, sharp discrimination
    dist_sig = {
        pair: np.sort(np.asarray(vals, dtype=float))[:16]
        for pair, vals in sorted(pair_dists.items())
    }
    return {
        "lengths": lengths_sorted,
        "angles": angles_sorted,
        "vol_pa": vol_pa,
        "pair_dists": dist_sig,
    }


def are_structures_duplicate(
    sig_a: dict[str, Any],
    sig_b: dict[str, Any],
    ltol: float = 0.03,
    atol_deg: float = 2.0,
    dtol_A: float = 0.08,
) -> bool:
    """Return True iff two same-stoichiometry, same-spacegroup primitives match geometrically within tolerances."""
    if abs(sig_a["vol_pa"] - sig_b["vol_pa"]) / max(sig_a["vol_pa"], 1e-6) > (ltol * 3.0):
        return False
    rel_l = np.max(np.abs(sig_a["lengths"] - sig_b["lengths"]) / np.maximum(sig_a["lengths"], 1e-6))
    if rel_l > ltol:
        return False
    if float(np.max(np.abs(sig_a["angles"] - sig_b["angles"]))) > atol_deg:
        return False

    pa, pb = sig_a["pair_dists"], sig_b["pair_dists"]
    if set(pa.keys()) != set(pb.keys()):
        return False
    for pair in pa:
        da, db = pa[pair], pb[pair]
        n = min(len(da), len(db))
        if abs(len(da) - len(db)) > 2:
            return False
        if n > 0 and float(np.max(np.abs(da[:n] - db[:n]))) > dtol_A:
            return False
    return True


def clean_crystal_pool(
    input_dir: Path,
    recipe: dict[str, Any],
    out_csv: Path,
    dropped_csv: Path | None = None,
) -> dict[str, int]:
    """Clean a raw CIF/POSCAR directory according to recipe['pool'] rules with exact stoichiometry+geometry dedup."""
    pool_cfg = recipe["pool"]
    excl_alloys = bool(pool_cfg.get("exclude_metallic_alloys", False))
    max_prim = int(pool_cfg.get("max_primitive_atoms", 32))
    symprec = float(pool_cfg.get("symprec_A", 1e-2))
    dedup = bool(pool_cfg.get("deduplicate_by_chemsys_sg", True))
    req_any = set(pool_cfg.get("required_elements_any") or [])
    forbid = set(pool_cfg.get("forbidden_elements") or [])

    files = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".cif", ".vasp", ".poscar"}
    )
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    # Bucket by (exact stoichiometry, sg_num, nprim), then compare full geometry signatures inside bucket!
    seen_buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = {}

    for fp in files:
        mid = re.sub(r"[^A-Za-z0-9_.-]", "_", fp.stem)
        try:
            raw = read(str(fp))
            prim, sg_num, sg_sym, csys = standardize_primitive(raw, symprec=symprec)
            syms = prim.get_chemical_symbols()
            elem_set = set(syms)
            formula = prim.get_chemical_formula(mode="hill")
            chemsys = canonical_chemsys(syms)
            stoich_key = canonical_stoichiometry_key(syms)

            if forbid and (elem_set & forbid):
                dropped.append({"material_id": mid, "formula": formula, "reason": "FORBIDDEN_ELEMENT", "cif_path": str(fp)})
                continue
            if req_any and not (elem_set & req_any):
                dropped.append({"material_id": mid, "formula": formula, "reason": "MISSING_REQUIRED_ELEMENT", "cif_path": str(fp)})
                continue
            if excl_alloys and not (elem_set & NONMETALS):
                dropped.append({"material_id": mid, "formula": formula, "reason": "METALLIC_ALLOY", "cif_path": str(fp)})
                continue
            if len(prim) > max_prim:
                dropped.append({"material_id": mid, "formula": formula, "reason": f"NPRIM_GT_{max_prim}", "cif_path": str(fp)})
                continue

            if dedup:
                bucket_key = (stoich_key, sg_num, len(prim))
                sig = compute_structure_geometry_signature(prim)
                existing_sigs = seen_buckets.setdefault(bucket_key, [])
                if any(are_structures_duplicate(sig, prev) for prev in existing_sigs):
                    dropped.append({"material_id": mid, "formula": formula, "reason": "DUPLICATE_STRUCTURE", "cif_path": str(fp)})
                    continue
                existing_sigs.append(sig)

            kept.append({
                "material_id": mid,
                "formula": formula,
                "chemsys": chemsys,
                "nprim": len(prim),
                "sg_number": sg_num,
                "sg_symbol": sg_sym,
                "crystal_system": csys,
                "cif_path": str(fp.resolve()),
            })
        except Exception as exc:
            dropped.append({"material_id": mid, "formula": "", "reason": f"PARSE_ERR:{type(exc).__name__}", "cif_path": str(fp)})

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fields = ["material_id", "formula", "chemsys", "nprim", "sg_number", "sg_symbol", "crystal_system", "cif_path"]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(kept)

    if dropped_csv is not None:
        dropped_csv.parent.mkdir(parents=True, exist_ok=True)
        with dropped_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["material_id", "formula", "reason", "cif_path"])
            w.writeheader()
            w.writerows(dropped)

    return {"scanned": len(files), "kept": len(kept), "dropped": len(dropped)}
