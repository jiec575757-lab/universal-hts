"""Thermodynamic phase-stability (E_hull) engine powered by pymatgen PhaseDiagram.

Computes energy above the convex hull (meV/atom) and competing decomposition products
for candidate compounds using:
  1) Local competing-phase reference entries (CSV/JSON),
  2) Self-consistent hull within a candidate pool, or
  3) Optional Materials Project reference entries via `mp_api`.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any


def _require_pymatgen():
    try:
        from pymatgen.analysis.phase_diagram import PDEntry, PhaseDiagram
        from pymatgen.core import Composition
        return Composition, PDEntry, PhaseDiagram
    except ImportError as exc:
        raise ImportError(
            "pymatgen is required for convex hull (E_hull) computation. "
            "Install it via: python3 check_env.py --recipe <yaml> --install-python"
        ) from exc


def compute_e_hull_entries(
    candidates: list[dict[str, Any]],
    reference_entries: list[dict[str, Any]] | None = None,
    *,
    energy_col: str = "energy_per_atom_eV",
    formula_col: str = "formula",
) -> list[dict[str, Any]]:
    """Compute E_hull (meV/atom) and decomposition reaction for each candidate.

    Each entry in `candidates` and `reference_entries` must provide a composition (`formula_col`)
    and total energy per atom (`energy_col`, eV/atom) or total energy (`total_energy_eV`).
    Groups candidates by chemical system (`chemsys`) and constructs a convex hull using all
    reference entries whose elements are subsets of the candidate's chemical system.
    """
    Composition, PDEntry, PhaseDiagram = _require_pymatgen()

    def _to_pd_entry(rec: dict[str, Any], tag: str) -> tuple[Any, set[str]]:
        comp = Composition(str(rec[formula_col]))
        n_atoms = float(comp.num_atoms)
        if energy_col in rec and rec[energy_col] is not None and str(rec[energy_col]).strip() != "":
            e_tot = float(rec[energy_col]) * n_atoms
        elif "total_energy_eV" in rec and rec["total_energy_eV"] is not None:
            e_tot = float(rec["total_energy_eV"])
        else:
            raise ValueError(f"Record missing '{energy_col}' and 'total_energy_eV': {rec}")
        entry = PDEntry(comp, e_tot, name=str(rec.get("material_id", tag)))
        elems = {el.symbol for el in comp.elements}
        return entry, elems

    ref_pool: list[tuple[Any, set[str]]] = []
    for i, r in enumerate(reference_entries or []):
        ref_pool.append(_to_pd_entry(r, f"ref_{i}"))

    cand_entries: list[tuple[dict[str, Any], Any, set[str]]] = []
    for i, c in enumerate(candidates):
        ent, elems = _to_pd_entry(c, f"cand_{i}")
        cand_entries.append((c, ent, elems))

    all_entries = ref_pool + [(ent, elems) for _, ent, elems in cand_entries]
    results: list[dict[str, Any]] = []

    for orig, ent, elems in cand_entries:
        sub_entries = [e for e, e_elems in all_entries if e_elems.issubset(elems)]
        present_elems = set()
        for e in sub_entries:
            present_elems.update(el.symbol for el in e.composition.elements)
        # Verify elemental endpoints exist in sub_entries
        elem_endpoints = {
            next(iter(e.composition.elements)).symbol
            for e in sub_entries
            if len(e.composition.elements) == 1
        }
        missing_endpoints = sorted(elems - elem_endpoints)
        row_out = dict(orig)
        if missing_endpoints:
            row_out["e_hull_meV_atom"] = float("nan")
            row_out["e_hull_status"] = "MISSING_ELEMENTAL_REFERENCES"
            row_out["missing_elements"] = ",".join(missing_endpoints)
            row_out["decomposition_products"] = ""
            results.append(row_out)
            continue

        pd = PhaseDiagram(sub_entries)
        decomp, e_above_hull_eV = pd.get_decomp_and_e_above_hull(ent, allow_negative=True)
        e_hull_meV = max(0.0, float(e_above_hull_eV) * 1000.0) if math.isfinite(e_above_hull_eV) else float("nan")
        decomp_str = " + ".join(
            f"{frac:.3f} {d_ent.composition.reduced_formula}"
            for d_ent, frac in sorted(decomp.items(), key=lambda kv: -kv[1])
        )
        row_out["e_hull_meV_atom"] = round(e_hull_meV, 3)
        row_out["e_hull_status"] = "OK"
        row_out["missing_elements"] = ""
        row_out["decomposition_products"] = decomp_str
        row_out["is_hull_stable_50meV"] = bool(e_hull_meV <= 50.0)
        results.append(row_out)

    return results


def load_reference_entries(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.get("entries", [])
    with open(p, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def run_hull_cli(
    *,
    candidates_csv: str | Path,
    references_path: str | Path | None,
    out_csv: str | Path,
    energy_col: str = "energy_per_atom_eV",
    formula_col: str = "formula",
) -> dict[str, Any]:
    """CLI entrypoint for `run_hts.py hull`."""
    with open(candidates_csv, "r", encoding="utf-8", newline="") as f:
        cands = list(csv.DictReader(f))
    refs = load_reference_entries(references_path) if references_path else []
    enriched = compute_e_hull_entries(cands, refs, energy_col=energy_col, formula_col=formula_col)

    out_p = Path(out_csv)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: list[str] = []
    for row in enriched:
        for k in row.keys():
            if k not in fieldnames:
                fieldnames.append(k)
    with open(out_p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(enriched)

    ok_vals = [float(r["e_hull_meV_atom"]) for r in enriched if r.get("e_hull_status") == "OK"]
    n_stable = sum(1 for v in ok_vals if v <= 50.0)
    summary = {
        "n_candidates": len(enriched),
        "n_evaluated": len(ok_vals),
        "n_missing_elemental_refs": len(enriched) - len(ok_vals),
        "n_stable_le_50meV": n_stable,
        "out_csv": str(out_p),
    }
    (out_p.parent / "hull_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
