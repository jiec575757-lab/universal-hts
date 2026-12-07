#!/usr/bin/env python3
"""Stage -1: Fetch crystal structures (CIF + metadata manifest) from Materials Project.

Security Contract:
  - NEVER accepts an API key committed into config files by default; reads MP_API_KEY
    from the process environment (or optional --api-key-env NAME).
  - Writes clean CIF files and a machine-readable manifest CSV for Stage 0/Stage 1 ingestion.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path
from typing import Any


def _load_mp_rester():
    try:
        from mp_api.client import MPRester
    except ImportError as exc:
        raise RuntimeError(
            "mp-api is not installed. Install via: pip install mp-api pymatgen"
        ) from exc
    return MPRester


def _parse_range(spec: str | None) -> tuple[float, float] | None:
    if not spec:
        return None
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 2:
        raise ValueError(f"Expected 'min,max' range, got '{spec}'")
    return (float(parts[0]), float(parts[1]))


def fetch_from_mp(
    out_dir: Path,
    api_key: str,
    material_ids: list[str] | None = None,
    formulas: list[str] | None = None,
    band_gap: tuple[float, float] | None = None,
    max_ehull: float | None = None,
    max_nsites: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Query Materials Project summary endpoint and export CIF files + metadata records."""
    MPRester = _load_mp_rester()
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
            if band_gap is not None:
                q["band_gap"] = band_gap
            if max_ehull is not None:
                q["energy_above_hull"] = (0.0, max_ehull)
            if max_nsites is not None:
                q["num_sites"] = (1, max_nsites)
            docs = list(mpr.materials.summary.search(**q))[:limit]

        for d in docs[:limit] if not material_ids else docs:
            mid = str(d.material_id)
            if mid in seen_ids or d.structure is None:
                continue
            seen_ids.add(mid)
            formula = str(d.formula_pretty)
            sg = str(d.symmetry.symbol) if d.symmetry else "unknown"
            cif_path = cif_dir / f"{mid}_{formula}.cif"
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
                    "mp_band_gap_eV": round(float(d.band_gap), 4) if d.band_gap is not None else "",
                    "cif_path": str(cif_path.relative_to(out_dir)),
                    "source": "MaterialsProject",
                }
            )

    manifest_path = out_dir / "fetched_manifest.csv"
    fieldnames = [
        "material_id",
        "formula",
        "spacegroup",
        "nsites",
        "energy_above_hull_eV",
        "mp_band_gap_eV",
        "cif_path",
        "source",
    ]
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch crystal CIF structures from Materials Project (reads API key from env)."
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for cifs/ and fetched_manifest.csv.")
    parser.add_argument("--ids", type=str, default="", help="Comma-separated MP material IDs (e.g. mp-149,mp-19717).")
    parser.add_argument("--formulas", type=str, default="", help="Comma-separated formulas (e.g. PbTe,Si,MgO).")
    parser.add_argument("--band-gap", type=str, default="", help="Optional band gap range 'min,max' in eV.")
    parser.add_argument("--max-ehull", type=float, default=None, help="Maximum energy above hull in eV/atom.")
    parser.add_argument("--max-nsites", type=int, default=None, help="Maximum number of sites in unit cell.")
    parser.add_argument("--limit", type=int, default=50, help="Max structures to download (default: 50).")
    parser.add_argument(
        "--api-key-env",
        type=str,
        default="MP_API_KEY",
        help="Environment variable holding the Materials Project API key (default: MP_API_KEY).",
    )
    args = parser.parse_args(argv)

    api_key = os.environ.get(args.api_key_env, "").strip()
    if not api_key:
        print(
            f"[fetch_structures] ERROR: environment variable '{args.api_key_env}' is not set.\n"
            f"  Export your Materials Project API key first (never commit keys into git):\n"
            f"    export {args.api_key_env}=<your_mp_api_key>",
            file=sys.stderr,
        )
        return 1

    ids = [x.strip() for x in args.ids.split(",") if x.strip()] or None
    formulas = [x.strip() for x in args.formulas.split(",") if x.strip()] or None
    bg = _parse_range(args.band_gap) if args.band_gap else None

    rows = fetch_from_mp(
        out_dir=args.out_dir,
        api_key=api_key,
        material_ids=ids,
        formulas=formulas,
        band_gap=bg,
        max_ehull=args.max_ehull,
        max_nsites=args.max_nsites,
        limit=args.limit,
    )
    print(f"[fetch_structures] Downloaded {len(rows)} CIF structure(s) -> {args.out_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
