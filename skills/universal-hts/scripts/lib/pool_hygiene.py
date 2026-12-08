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
    # Preserve 2D/slab supercells with an explicit vacuum gap instead of 3D primitive reduction
    if detect_vacuum_axis(atoms) is not None:
        return atoms.copy(), sg_num, sg_sym, sg_to_crystal_system(sg_num)
    std = spglib.standardize_cell(cell, to_primitive=True, no_idealize=False, symprec=symprec)
    prim = Atoms(numbers=std[2], cell=std[0], scaled_positions=std[1], pbc=True) if std is not None else atoms.copy()
    return prim, sg_num, sg_sym, sg_to_crystal_system(sg_num)


def detect_vacuum_axis(atoms: Atoms, min_gap_A: float = 6.0) -> int | None:
    """Detect if a periodic cell contains a vacuum slab (>= min_gap_A) along one lattice axis (0, 1, or 2)."""
    if len(atoms) == 0:
        return None
    cell = atoms.get_cell().array
    vol = abs(float(np.linalg.det(cell)))
    if vol < 1e-6:
        return None
    scaled = atoms.get_scaled_positions() % 1.0
    vacuum_axes: list[tuple[float, int]] = []
    for axis in range(3):
        j, k = (axis + 1) % 3, (axis + 2) % 3
        area = float(np.linalg.norm(np.cross(cell[j], cell[k])))
        height = vol / max(area, 1e-8)
        if height < min_gap_A:
            continue
        coords = np.sort(scaled[:, axis])
        if len(coords) == 1:
            max_frac_gap = 1.0
        else:
            diffs = np.diff(coords)
            wrap = (1.0 - coords[-1]) + coords[0]
            max_frac_gap = float(max(np.max(diffs), wrap))
        gap_A = max_frac_gap * height
        if gap_A >= min_gap_A:
            vacuum_axes.append((gap_A, axis))
    if len(vacuum_axes) == 1:
        return vacuum_axes[0][1]
    return None


def compute_structure_geometry_signature(prim: Atoms, cutoff: float = 5.5) -> dict[str, Any]:
    """Compute a rotation/translation/origin-invariant geometry signature for duplicate structure matching.

    Automatically detects 2D/Slab structures with a vacuum axis (>= 6 A) so two identical slabs differing
    only in vacuum thickness (e.g. 15 A vs 22 A) match on their in-plane lattice & pair distances.
    """
    cellpar = prim.cell.cellpar()
    vac_axis = detect_vacuum_axis(prim)
    if vac_axis is not None:
        inplane_idx = [i for i in range(3) if i != vac_axis]
        lengths_sorted = np.sort(np.array([cellpar[i] for i in inplane_idx], dtype=float))
        # Angle between the two in-plane vectors is cellpar[3 + vac_axis]
        angles_sorted = np.array([cellpar[3 + vac_axis]], dtype=float)
        cell = prim.get_cell().array
        area = float(np.linalg.norm(np.cross(cell[inplane_idx[0]], cell[inplane_idx[1]])))
        measure_pa = area / max(len(prim), 1)
    else:
        lengths_sorted = np.sort(cellpar[:3])
        angles_sorted = np.sort(cellpar[3:])
        measure_pa = float(prim.get_volume() / max(len(prim), 1))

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
        "is_slab_2d": vac_axis is not None,
        "lengths": lengths_sorted,
        "angles": angles_sorted,
        "vol_pa": measure_pa,
        "pair_dists": dist_sig,
    }


def are_structures_duplicate(
    sig_a: dict[str, Any],
    sig_b: dict[str, Any],
    ltol: float = 0.03,
    atol_deg: float = 2.0,
    dtol_A: float = 0.08,
) -> bool:
    """Return True iff two same-stoichiometry, same-spacegroup structures match geometrically within tolerances."""
    if bool(sig_a.get("is_slab_2d", False)) != bool(sig_b.get("is_slab_2d", False)):
        return False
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
    references_csv: Path | None = None,
) -> dict[str, int]:
    """Clean a raw CIF/POSCAR directory according to recipe['pool'] rules with exact stoichiometry+geometry dedup.

    If `references_csv` is provided (e.g., classic benchmark controls with expected_label / reference_value),
    existing matching structures in the pool are tagged with `is_reference=True` (no duplicate added), and
    any missing reference structures are cleanly merged into the unified pool.
    """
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
    # Bucket by (exact stoichiometry, sg_num, nprim), storing (geometry_signature, kept_index)
    seen_buckets: dict[tuple[Any, ...], list[tuple[dict[str, Any], int]]] = {}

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

            sig = compute_structure_geometry_signature(prim)
            bucket_key = (stoich_key, sg_num, len(prim))
            if dedup:
                existing_entries = seen_buckets.setdefault(bucket_key, [])
                if any(are_structures_duplicate(sig, prev_sig) for prev_sig, _ in existing_entries):
                    dropped.append({"material_id": mid, "formula": formula, "reason": "DUPLICATE_STRUCTURE", "cif_path": str(fp)})
                    continue
                existing_entries.append((sig, len(kept)))

            kept.append({
                "material_id": mid,
                "formula": formula,
                "chemsys": chemsys,
                "nprim": len(prim),
                "sg_number": sg_num,
                "sg_symbol": sg_sym,
                "crystal_system": csys,
                "cif_path": str(fp.resolve()),
                "is_reference": "False",
                "expected_label": "",
                "reference_value": "",
            })
        except Exception as exc:
            dropped.append({"material_id": mid, "formula": "", "reason": f"PARSE_ERR:{type(exc).__name__}", "cif_path": str(fp)})

    # Optionally merge classic reference/benchmark materials into the unified pool
    n_references = 0
    if references_csv is not None and references_csv.is_file():
        ref_base = references_csv.resolve().parent
        ref_rows = list(csv.DictReader(references_csv.open(encoding="utf-8")))
        for rr in ref_rows:
            raw_cif = str(rr.get("cif_path", "")).strip()
            if not raw_cif:
                continue
            cif_p = Path(raw_cif)
            if not cif_p.is_absolute():
                cif_p = (ref_base / cif_p).resolve()
            if not cif_p.is_file():
                continue

            exp_lbl = str(rr.get("expected_label", "")).strip()
            ref_val = str(rr.get("reference_value", "")).strip()
            ref_mid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(rr.get("material_id", "") or cif_p.stem))
            try:
                raw = read(str(cif_p))
                prim, sg_num, sg_sym, csys = standardize_primitive(raw, symprec=symprec)
                syms = prim.get_chemical_symbols()
                formula = prim.get_chemical_formula(mode="hill")
                chemsys = canonical_chemsys(syms)
                stoich_key = canonical_stoichiometry_key(syms)
                sig = compute_structure_geometry_signature(prim)
                bucket_key = (stoich_key, sg_num, len(prim))

                matched_idx = None
                for prev_sig, k_idx in seen_buckets.get(bucket_key, []):
                    if are_structures_duplicate(sig, prev_sig):
                        matched_idx = k_idx
                        break
                if matched_idx is None:
                    for k_idx, krow in enumerate(kept):
                        if krow["material_id"] == ref_mid:
                            matched_idx = k_idx
                            break

                if matched_idx is not None:
                    kept[matched_idx]["is_reference"] = "True"
                    if exp_lbl:
                        kept[matched_idx]["expected_label"] = exp_lbl
                    if ref_val:
                        kept[matched_idx]["reference_value"] = ref_val
                else:
                    seen_buckets.setdefault(bucket_key, []).append((sig, len(kept)))
                    kept.append({
                        "material_id": ref_mid,
                        "formula": formula,
                        "chemsys": chemsys,
                        "nprim": len(prim),
                        "sg_number": sg_num,
                        "sg_symbol": sg_sym,
                        "crystal_system": csys,
                        "cif_path": str(cif_p.resolve()),
                        "is_reference": "True",
                        "expected_label": exp_lbl,
                        "reference_value": ref_val,
                    })
                n_references += 1
            except Exception as exc:
                dropped.append({"material_id": ref_mid, "formula": "", "reason": f"REF_PARSE_ERR:{type(exc).__name__}", "cif_path": str(cif_p)})

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "material_id", "formula", "chemsys", "nprim", "sg_number",
        "sg_symbol", "crystal_system", "cif_path",
        "is_reference", "expected_label", "reference_value",
    ]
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

    return {"scanned": len(files), "kept": len(kept), "dropped": len(dropped), "references": n_references}
