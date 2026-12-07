"""Stage 0: Universal crystal pool cleaning, spglib primitive reduction, and deduplication."""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import spglib
from ase import Atoms
from ase.io import read

NONMETALS = {
    "H", "B", "C", "N", "O", "F", "Si", "P", "S", "Cl",
    "Ge", "As", "Se", "Br", "Sb", "Te", "I", "At",
}


def canonical_chemsys(symbols: list[str]) -> str:
    return "-".join(sorted(set(symbols)))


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


def clean_crystal_pool(
    input_dir: Path,
    recipe: dict[str, Any],
    out_csv: Path,
    dropped_csv: Path | None = None,
) -> dict[str, int]:
    """Clean a raw CIF/POSCAR directory according to recipe['pool'] rules."""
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
    seen_keys: set[tuple[str, int, int]] = set()

    for fp in files:
        mid = re.sub(r"[^A-Za-z0-9_.-]", "_", fp.stem)
        try:
            raw = read(str(fp))
            prim, sg_num, sg_sym, csys = standardize_primitive(raw, symprec=symprec)
            syms = prim.get_chemical_symbols()
            elem_set = set(syms)
            formula = prim.get_chemical_formula(mode="hill")
            chemsys = canonical_chemsys(syms)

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
            dedup_key = (chemsys, sg_num, len(prim))
            if dedup and dedup_key in seen_keys:
                dropped.append({"material_id": mid, "formula": formula, "reason": "DUPLICATE_CHEMSYS_SG", "cif_path": str(fp)})
                continue
            seen_keys.add(dedup_key)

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
