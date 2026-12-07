#!/usr/bin/env python3
"""Stage -1: Unified public crystal-structure fetcher CLI (OPTIMADE / Materials Project / JARVIS).

Examples:
  # 1) Zero-key, zero-extra-deps OPTIMADE query (MP / OQMD / COD / AFLOW / Materials Cloud / JARVIS):
  python3 fetch_structures.py --source optimade --provider mp --elements Si,O --max-nsites 12 --limit 10 --out-dir ./raw_pool

  # 2) Materials Project API (reads MP_API_KEY from environment; never commit keys):
  MP_API_KEY=... python3 fetch_structures.py --source mp --ids mp-149,mp-19717 --out-dir ./mp_pool

  # 3) JARVIS-DFT (uses jarvis-tools if installed, or automatically falls back to JARVIS OPTIMADE v1):
  python3 fetch_structures.py --source jarvis --elements Si --max-nsites 8 --limit 10 --out-dir ./jarvis_pool
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.structure_fetchers import (
    OPTIMADE_PROVIDERS,
    fetch_jarvis,
    fetch_mp,
    fetch_optimade,
)


def _parse_range(spec: str | None) -> tuple[float, float] | None:
    if not spec:
        return None
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 2:
        raise ValueError(f"Expected 'min,max' range, got '{spec}'")
    return (float(parts[0]), float(parts[1]))


def _split_csv(val: str) -> list[str] | None:
    items = [x.strip() for x in val.split(",") if x.strip()]
    return items or None


def add_fetch_arguments(parser: argparse.ArgumentParser) -> None:
    """Attach unified Stage -1 fetcher arguments to either standalone CLI or `run_hts.py fetch`."""
    parser.add_argument(
        "--source",
        choices=["optimade", "mp", "jarvis"],
        default="optimade",
        help="Public structure backend: optimade (default, no API key), mp (MP_API_KEY), or jarvis.",
    )
    parser.add_argument(
        "--provider",
        type=str,
        default="mp",
        help=f"OPTIMADE provider preset ({', '.join(sorted(OPTIMADE_PROVIDERS))}). Used when --source optimade.",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default="",
        help="Custom OPTIMADE v1 base URL (overrides --provider).",
    )
    parser.add_argument(
        "--filter",
        dest="raw_filter",
        type=str,
        default="",
        help="Raw OPTIMADE filter expression (e.g. 'elements HAS ALL \"Li\",\"P\" AND nsites <= 24').",
    )
    parser.add_argument(
        "--dataset",
        type=str,
        default="dft_3d",
        help="JARVIS dataset name (e.g. dft_3d, dft_2d). Used when --source jarvis with jarvis-tools.",
    )
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for cifs/ and fetched_manifest.csv.")
    parser.add_argument("--ids", type=str, default="", help="Comma-separated material IDs (e.g. mp-149,mp-19717).")
    parser.add_argument("--formulas", type=str, default="", help="Comma-separated formulas (e.g. PbTe,Si,MgO).")
    parser.add_argument("--elements", type=str, default="", help="Comma-separated required elements (e.g. Li,P,S).")
    parser.add_argument("--band-gap", type=str, default="", help="Optional band gap range 'min,max' in eV (mp/jarvis).")
    parser.add_argument("--max-ehull", type=float, default=None, help="Maximum energy above hull in eV/atom (mp/jarvis).")
    parser.add_argument("--max-nsites", type=int, default=None, help="Maximum number of sites in unit cell.")
    parser.add_argument("--limit", type=int, default=20, help="Max structures to download (default: 20).")
    parser.add_argument(
        "--api-key-env",
        type=str,
        default="MP_API_KEY",
        help="Environment variable holding the Materials Project API key (default: MP_API_KEY).",
    )


def run_fetch_from_args(args: argparse.Namespace) -> int:
    ids = _split_csv(args.ids)
    formulas = _split_csv(args.formulas)
    elements = _split_csv(args.elements)
    bg = _parse_range(args.band_gap) if args.band_gap else None

    if args.source == "optimade":
        rows = fetch_optimade(
            out_dir=args.out_dir,
            provider=args.provider,
            base_url=args.base_url or None,
            raw_filter=args.raw_filter,
            ids=ids,
            formulas=formulas,
            elements=elements,
            max_nsites=args.max_nsites,
            limit=args.limit,
        )
    elif args.source == "mp":
        api_key = os.environ.get(args.api_key_env, "").strip()
        if not api_key:
            print(
                f"[fetch_structures] ERROR: environment variable '{args.api_key_env}' is not set.\n"
                f"  Export your Materials Project API key first (never commit keys into git):\n"
                f"    export {args.api_key_env}=<your_mp_api_key>\n"
                f"  Or use the zero-key OPTIMADE backend instead:\n"
                f"    --source optimade --provider mp",
                file=sys.stderr,
            )
            return 1
        rows = fetch_mp(
            out_dir=args.out_dir,
            api_key=api_key,
            material_ids=ids,
            formulas=formulas,
            elements=elements,
            band_gap=bg,
            max_ehull=args.max_ehull,
            max_nsites=args.max_nsites,
            limit=args.limit,
        )
    elif args.source == "jarvis":
        rows = fetch_jarvis(
            out_dir=args.out_dir,
            dataset=args.dataset,
            ids=ids,
            formulas=formulas,
            elements=elements,
            band_gap=bg,
            max_ehull=args.max_ehull,
            max_nsites=args.max_nsites,
            limit=args.limit,
        )
    else:
        print(f"[fetch_structures] ERROR: unsupported source '{args.source}'", file=sys.stderr)
        return 1

    print(
        f"[fetch_structures:{args.source}] Downloaded {len(rows)} CIF structure(s) -> {args.out_dir.resolve()}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage -1 unified public crystal-structure fetcher (OPTIMADE / Materials Project / JARVIS)."
    )
    add_fetch_arguments(parser)
    args = parser.parse_args(argv)
    return run_fetch_from_args(args)


if __name__ == "__main__":
    raise SystemExit(main())
