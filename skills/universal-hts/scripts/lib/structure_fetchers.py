"""Stage -1: Unified public crystal-structure fetchers (OPTIMADE, Materials Project, JARVIS).

Design & Security Contracts:
  - OPTIMADE works out-of-the-box with ZERO extra pip packages and NO API key (pure stdlib urllib + ASE).
  - Materials Project (`mp`) strictly reads API keys from environment variables (never hardcoded).
  - JARVIS (`jarvis`) supports `jarvis-tools` (`dft_3d` / `dft_2d`) with automatic fallback to the
    public JARVIS OPTIMADE v1 endpoint when `jarvis-tools` is not installed.
  - All backends export portable relative `cif_path` entries into `fetched_manifest.csv`.
"""
from __future__ import annotations

import csv
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from ase import Atoms
from ase.io import write as ase_write

OPTIMADE_PROVIDERS: dict[str, str] = {
    "mp": "https://optimade.materialsproject.org/v1",
    "oqmd": "https://oqmd.org/optimade/v1",
    "cod": "https://www.crystallography.net/cod/optimade/v1",
    "aflow": "https://aflow.org/API/optimade/v1",
    "mcloud": "https://aiida.materialscloud.org/mc3d/optimade/v1",
    "jarvis": "https://jarvis.nist.gov/optimade/jarvisdft/v1",
}

MANIFEST_FIELDS = [
    "material_id",
    "formula",
    "spacegroup",
    "nsites",
    "energy_above_hull_eV",
    "band_gap_eV",
    "cif_path",
    "source",
]

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_filename(text: str) -> str:
    return _SAFE_NAME_RE.sub("_", str(text).strip()).strip("_") or "struct"


def write_manifest(out_dir: Path, rows: list[dict[str, Any]]) -> Path:
    manifest_path = out_dir / "fetched_manifest.csv"
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in MANIFEST_FIELDS})
    return manifest_path


def build_optimade_filter(
    raw_filter: str = "",
    ids: list[str] | None = None,
    formulas: list[str] | None = None,
    elements: list[str] | None = None,
    max_nsites: int | None = None,
) -> str:
    """Build a valid OPTIMADE v1 filter expression from structured CLI arguments."""
    clauses: list[str] = []
    if raw_filter and raw_filter.strip():
        clauses.append(f"({raw_filter.strip()})")
    if ids:
        id_expr = " OR ".join(f'id="{i}"' for i in ids)
        clauses.append(f"({id_expr})")
    if formulas:
        fm_expr = " OR ".join(f'chemical_formula_reduced="{fm}"' for fm in formulas)
        clauses.append(f"({fm_expr})")
    if elements:
        el_list = ",".join(f'"{e}"' for e in elements)
        clauses.append(f"(elements HAS ALL {el_list})")
    if max_nsites is not None:
        clauses.append(f"(nsites <= {int(max_nsites)})")
    return " AND ".join(clauses)


def optimade_entry_to_atoms(entry: dict[str, Any]) -> Atoms:
    """Convert an OPTIMADE v1 structure JSON entry to an ASE Atoms object."""
    attrs = entry.get("attributes") or {}
    lattice = attrs.get("lattice_vectors")
    positions = attrs.get("cartesian_site_positions")
    site_species = attrs.get("species_at_sites")
    if not lattice or not positions or not site_species:
        raise ValueError(f"Entry '{entry.get('id')}' missing lattice_vectors/positions/species_at_sites")

    # Resolve species labels -> chemical symbols (handles labeled sites like 'Fe1' -> 'Fe')
    sym_map: dict[str, str] = {}
    for sp in attrs.get("species") or []:
        sp_name = sp.get("name")
        chem_syms = sp.get("chemical_symbols") or []
        concs = sp.get("concentration") or []
        if sp_name and chem_syms:
            # Skip partial/disordered occupancies or vacancies cleanly
            if len(chem_syms) > 1 or chem_syms[0] in {"vacancy", "X"}:
                raise ValueError(f"Entry '{entry.get('id')}' has disordered/vacancy species '{sp_name}'")
            if concs and abs(float(concs[0]) - 1.0) > 1e-3:
                raise ValueError(f"Entry '{entry.get('id')}' has partial occupancy on '{sp_name}'")
            sym_map[sp_name] = str(chem_syms[0])

    symbols: list[str] = []
    for s in site_species:
        sym = sym_map.get(s, re.sub(r"[^A-Za-z]", "", str(s)))
        if not sym or sym in {"vacancy", "X"}:
            raise ValueError(f"Entry '{entry.get('id')}' contains non-atomic species '{s}'")
        symbols.append(sym)

    dims = attrs.get("dimension_types") or [1, 1, 1]
    pbc = [bool(int(d)) for d in dims[:3]]
    return Atoms(symbols=symbols, positions=positions, cell=lattice, pbc=pbc)


def fetch_optimade(
    out_dir: Path,
    provider: str = "mp",
    base_url: str | None = None,
    raw_filter: str = "",
    ids: list[str] | None = None,
    formulas: list[str] | None = None,
    elements: list[str] | None = None,
    max_nsites: int | None = None,
    limit: int = 20,
    timeout: int = 25,
) -> list[dict[str, Any]]:
    """Fetch crystal structures via any OPTIMADE v1 endpoint using Python stdlib only (no API key)."""
    if base_url:
        root_url = base_url.rstrip("/")
        source_tag = f"OPTIMADE:{root_url}"
    else:
        key = provider.strip().lower()
        if key not in OPTIMADE_PROVIDERS:
            raise ValueError(
                f"Unknown OPTIMADE provider '{provider}'. Choose from {sorted(OPTIMADE_PROVIDERS)} or pass --base-url."
            )
        root_url = OPTIMADE_PROVIDERS[key].rstrip("/")
        source_tag = f"OPTIMADE:{key}"

    out_dir = Path(out_dir).resolve()
    cif_dir = out_dir / "cifs"
    cif_dir.mkdir(parents=True, exist_ok=True)

    filt = build_optimade_filter(
        raw_filter=raw_filter,
        ids=ids,
        formulas=formulas,
        elements=elements,
        max_nsites=max_nsites,
    )
    params: dict[str, Any] = {"page_limit": min(max(1, int(limit)), 50)}
    if filt:
        params["filter"] = filt
    next_url: str | None = f"{root_url}/structures?{urllib.parse.urlencode(params)}"

    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    while next_url and len(rows) < limit:
        req = urllib.request.Request(
            next_url,
            headers={"User-Agent": "universal-hts/2.4 (OPTIMADE client)", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        entries = payload.get("data") or []
        if not entries:
            break

        for entry in entries:
            if len(rows) >= limit:
                break
            mid = str(entry.get("id", "")).strip()
            if not mid or mid in seen_ids:
                continue
            try:
                atoms = optimade_entry_to_atoms(entry)
            except Exception:
                continue
            seen_ids.add(mid)
            attrs = entry.get("attributes") or {}
            formula = str(attrs.get("chemical_formula_reduced") or atoms.get_chemical_formula(mode="reduce"))
            fname = f"{_safe_filename(mid)}_{_safe_filename(formula)}.cif"
            cif_path = cif_dir / fname
            ase_write(str(cif_path), atoms, format="cif")
            rows.append(
                {
                    "material_id": mid,
                    "formula": formula,
                    "spacegroup": "",
                    "nsites": len(atoms),
                    "energy_above_hull_eV": "",
                    "band_gap_eV": "",
                    "cif_path": str(cif_path.relative_to(out_dir)),
                    "source": source_tag,
                }
            )

        links = payload.get("links") or {}
        nxt = links.get("next")
        next_url = nxt.get("href") if isinstance(nxt, dict) else (nxt if isinstance(nxt, str) else None)

    write_manifest(out_dir, rows)
    return rows


def fetch_mp(
    out_dir: Path,
    api_key: str,
    material_ids: list[str] | None = None,
    formulas: list[str] | None = None,
    elements: list[str] | None = None,
    band_gap: tuple[float, float] | None = None,
    max_ehull: float | None = None,
    max_nsites: int | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Query Materials Project summary endpoint (mp-api) and export portable CIFs + manifest."""
    try:
        from mp_api.client import MPRester
    except ImportError as exc:
        raise RuntimeError(
            "mp-api is not installed. Install via `pip install mp-api pymatgen`, "
            "or use `--source optimade --provider mp` (requires no API key)."
        ) from exc

    out_dir = Path(out_dir).resolve()
    cif_dir = out_dir / "cifs"
    cif_dir.mkdir(parents=True, exist_ok=True)

    fields = [
        "material_id",
        "formula_pretty",
        "symmetry",
        "energy_above_hull",
        "band_gap",
        "nsites",
        "structure",
    ]
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    with MPRester(api_key) as mpr:
        docs: list[Any] = []
        if material_ids:
            docs = list(mpr.materials.summary.search(material_ids=material_ids, fields=fields))
        elif formulas:
            for fm in formulas:
                q: dict[str, Any] = {"formula": fm, "fields": fields}
                if max_ehull is not None:
                    q["energy_above_hull"] = (0.0, max_ehull)
                if max_nsites is not None:
                    q["num_sites"] = (1, max_nsites)
                sub = list(mpr.materials.summary.search(**q))
                sub.sort(key=lambda d: (float(d.energy_above_hull or 999.0), int(d.nsites or 999)))
                docs.extend(sub[:limit])
        else:
            q = {"fields": fields}
            if elements:
                q["elements"] = elements
            if band_gap is not None:
                q["band_gap"] = band_gap
            if max_ehull is not None:
                q["energy_above_hull"] = (0.0, max_ehull)
            if max_nsites is not None:
                q["num_sites"] = (1, max_nsites)
            docs = list(mpr.materials.summary.search(**q))[:limit]

        target_docs = docs if material_ids else docs[:limit]
        for d in target_docs:
            mid = str(d.material_id)
            if mid in seen_ids or d.structure is None:
                continue
            seen_ids.add(mid)
            formula = str(d.formula_pretty)
            sg = str(d.symmetry.symbol) if d.symmetry else "unknown"
            cif_path = cif_dir / f"{_safe_filename(mid)}_{_safe_filename(formula)}.cif"
            d.structure.to(filename=str(cif_path), fmt="cif")
            rows.append(
                {
                    "material_id": mid,
                    "formula": formula,
                    "spacegroup": sg,
                    "nsites": int(d.nsites) if d.nsites is not None else len(d.structure),
                    "energy_above_hull_eV": round(float(d.energy_above_hull), 6)
                    if d.energy_above_hull is not None
                    else "",
                    "band_gap_eV": round(float(d.band_gap), 4) if d.band_gap is not None else "",
                    "cif_path": str(cif_path.relative_to(out_dir)),
                    "source": "MaterialsProject",
                }
            )

    write_manifest(out_dir, rows)
    return rows


def fetch_jarvis(
    out_dir: Path,
    dataset: str = "dft_3d",
    ids: list[str] | None = None,
    formulas: list[str] | None = None,
    elements: list[str] | None = None,
    band_gap: tuple[float, float] | None = None,
    max_ehull: float | None = None,
    max_nsites: int | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Fetch JARVIS-DFT structures via jarvis-tools (or fallback to JARVIS OPTIMADE v1 endpoint)."""
    try:
        from jarvis.core.atoms import Atoms as JAtoms
        from jarvis.db.figshare import data as jarvis_data
    except ImportError:
        # Zero-dependency fallback via JARVIS official OPTIMADE v1 endpoint
        return fetch_optimade(
            out_dir=out_dir,
            provider="jarvis",
            ids=ids,
            formulas=formulas,
            elements=elements,
            max_nsites=max_nsites,
            limit=limit,
        )

    out_dir = Path(out_dir).resolve()
    cif_dir = out_dir / "cifs"
    cif_dir.mkdir(parents=True, exist_ok=True)

    records = jarvis_data(dataset)
    id_set = set(ids or [])
    fm_set = set(formulas or [])
    el_set = set(elements or [])

    rows: list[dict[str, Any]] = []
    for rec in records:
        if len(rows) >= limit:
            break
        jid = str(rec.get("jid", "")).strip()
        fm = str(rec.get("formula", "")).strip()
        if id_set and jid not in id_set:
            continue
        if fm_set and fm not in fm_set:
            continue
        atoms_dict = rec.get("atoms")
        if not isinstance(atoms_dict, dict):
            continue
        ja = JAtoms.from_dict(atoms_dict)
        if el_set and not el_set.issubset(set(ja.elements)):
            continue
        if max_nsites is not None and ja.num_atoms > max_nsites:
            continue
        bg_val = rec.get("optb88vdw_bandgap")
        if band_gap is not None:
            try:
                bgf = float(bg_val)
            except Exception:
                continue
            if bgf < band_gap[0] or bgf > band_gap[1]:
                continue
        eh_val = rec.get("ehull")
        if max_ehull is not None:
            try:
                ehf = float(eh_val)
            except Exception:
                continue
            if ehf > max_ehull:
                continue

        cif_path = cif_dir / f"{_safe_filename(jid)}_{_safe_filename(fm)}.cif"
        ja.write_cif(str(cif_path))
        rows.append(
            {
                "material_id": jid,
                "formula": fm,
                "spacegroup": str(rec.get("spg_symbol", "")),
                "nsites": int(ja.num_atoms),
                "energy_above_hull_eV": eh_val if eh_val not in (None, "na") else "",
                "band_gap_eV": bg_val if bg_val not in (None, "na") else "",
                "cif_path": str(cif_path.relative_to(out_dir)),
                "source": f"JARVIS:{dataset}",
            }
        )

    write_manifest(out_dir, rows)
    return rows
