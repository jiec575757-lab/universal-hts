#!/usr/bin/env python3
"""Recipe-driven 3-tier environment probe and safe bootstrapper for universal-hts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.env_bootstrap import (
    discover_local_screening_tools,
    format_local_tools_inventory,
    format_probe_report,
    install_tier1_python,
    install_tier2_tools,
    probe_environment,
    render_tier3_env_template,
)


def _load_recipe_safe(recipe_path: Path) -> dict[str, Any]:
    try:
        from lib.recipe_loader import load_recipe
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PyYAML is required to parse recipe YAML files. Run first:\n"
            f"  python3 {Path(__file__).name} --install-python"
        ) from exc
    return load_recipe(recipe_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Probe local screening tools/trained models & recipe dependencies across 3 safety tiers."
    )
    parser.add_argument("--recipe", type=Path, default=None, help="Optional recipe YAML for domain-specific probing.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON report.")
    parser.add_argument(
        "--discover-tools",
        action="store_true",
        help="Scan local hardware, installed MLIP/materials packages, pre-trained model weights, DFT binaries & plugins.",
    )
    parser.add_argument(
        "--scan-dir",
        type=Path,
        action="append",
        default=[],
        help="Additional directory to scan for local pre-trained model weights (repeatable).",
    )
    parser.add_argument(
        "--save-inventory",
        type=Path,
        default=None,
        help="Save local tools & pre-trained model discovery inventory to a JSON file.",
    )
    parser.add_argument(
        "--install-python",
        action="store_true",
        help="Install missing Tier-1 lightweight Python packages (use --venv to isolate).",
    )
    parser.add_argument(
        "--install-tier2",
        action="store_true",
        help="Install missing Tier-2 heavy MLIP packages (REQUIRES --confirm-heavy).",
    )
    parser.add_argument(
        "--confirm-heavy",
        action="store_true",
        help="Explicit user confirmation to download heavy Tier-2 MLIP packages / model weights.",
    )
    parser.add_argument(
        "--venv",
        type=Path,
        default=None,
        help="Isolated virtual environment directory to create/use for installations (recommended).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned venv/pip commands without executing them.",
    )
    parser.add_argument(
        "--write-env-template",
        type=Path,
        default=None,
        help="Write a ready-to-edit shell environment template for missing Tier-3 DFT/HPC tools.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any Tier-1/2/3 dependency is missing.",
    )
    args = parser.parse_args(argv)

    recipe: dict[str, Any] | None = None
    if args.recipe is not None:
        try:
            recipe = _load_recipe_safe(args.recipe)
        except Exception as exc:
            print(f"[check_env] ERROR: {exc}", file=sys.stderr)
            return 1

    if args.discover_tools or args.save_inventory is not None:
        inv = discover_local_screening_tools(extra_dirs=args.scan_dir, recipe=recipe)
        if args.save_inventory is not None:
            args.save_inventory.parent.mkdir(parents=True, exist_ok=True)
            args.save_inventory.write_text(json.dumps(inv, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.json:
            print(json.dumps(inv, indent=2, ensure_ascii=False))
        else:
            print(format_local_tools_inventory(inv))
            if args.save_inventory is not None:
                print(f"\n[check_env] Saved local tools inventory -> {args.save_inventory}")
        return 0

    report = probe_environment(recipe)
    actions: dict[str, Any] = {}
    exit_code = 0

    if args.install_python:
        pkgs = [item["pip"] for item in report["auto_installable_tier1"]]
        actions["tier1_install"] = install_tier1_python(pkgs, venv_dir=args.venv, dry_run=args.dry_run)
        if not args.dry_run and args.venv is None:
            report = probe_environment(recipe)

    if args.install_tier2:
        try:
            actions["tier2_install"] = install_tier2_tools(
                report["confirm_install_tier2"],
                venv_dir=args.venv,
                confirmed=args.confirm_heavy,
                dry_run=args.dry_run,
            )
            if not args.dry_run and args.venv is None:
                report = probe_environment(recipe)
        except PermissionError as exc:
            actions["tier2_install_blocked"] = str(exc)
            if args.json:
                print(json.dumps({"probe": report, "actions": actions}, indent=2, ensure_ascii=False))
            else:
                print(format_probe_report(report))
                print(f"\n[BLOCKED] {exc}", file=sys.stderr)
            return 1

    if args.write_env_template is not None:
        tpl = render_tier3_env_template(
            report["manual_config_tier3"],
            recipe_name=report.get("recipe_name"),
        )
        args.write_env_template.parent.mkdir(parents=True, exist_ok=True)
        args.write_env_template.write_text(tpl, encoding="utf-8")
        actions["env_template_written"] = str(args.write_env_template.resolve())

    if args.json:
        payload: dict[str, Any] = dict(report)
        if actions:
            payload["actions"] = actions
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(format_probe_report(report))
        if actions.get("tier1_install"):
            t1 = actions["tier1_install"]
            tag = "DRY-RUN" if t1.get("dry_run") else "INSTALLED"
            print(f"\n[Tier-1 {tag}] target_python={t1.get('target_python')}")
            for cmd in t1.get("shell_commands", []):
                print(f"  $ {cmd}")
        if actions.get("tier2_install"):
            t2 = actions["tier2_install"]
            tag = "DRY-RUN" if t2.get("dry_run") else "INSTALLED"
            print(f"\n[Tier-2 {tag}] target_python={t2.get('target_python')}")
            for cmd in t2.get("shell_commands", []):
                print(f"  $ {cmd}")
            for mtool in t2.get("manual_source_tools", []):
                print(f"  [MANUAL UPSTREAM] {mtool['name']} ({mtool['approx_size']}): {mtool['notes']}")
        if actions.get("env_template_written"):
            print(f"\n[Tier-3 Template] Written to: {actions['env_template_written']}")

    if not report["core_ready"] and not args.dry_run:
        exit_code = 1
    if args.strict:
        s = report["summary"]
        if (s["tier1_missing_count"] + s["tier2_missing_count"] + s["tier3_missing_count"]) > 0:
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
