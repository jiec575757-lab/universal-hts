"""Recipe-driven 3-tier dependency probe and safe environment bootstrapper for universal-hts.

Safety Boundaries:
  - Tier 1 (lightweight open-source Python packages): probe + optional isolated venv auto-install.
  - Tier 2 (heavy MLIPs / multi-hundred-MB weights): NEVER downloaded silently; requires explicit
    user confirmation (`confirmed=True` / `--confirm-heavy`).
  - Tier 3 (licensed DFT binaries & pseudopotentials like VASP/POTCAR or HPC-managed QE):
    NEVER downloaded; only probed via PATH/env vars with guided env-template generation.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

DEFAULT_CORE_PACKAGES: list[str] = ["pyyaml", "numpy", "scipy", "ase", "spglib"]

PACKAGE_IMPORT_MAP: dict[str, str] = {
    "pyyaml": "yaml",
    "scikit-learn": "sklearn",
    "mace-torch": "mace",
    "boltztrap2": "BoltzTraP2",
    "ase": "ase",
    "numpy": "numpy",
    "scipy": "scipy",
    "spglib": "spglib",
    "phonopy": "phonopy",
    "phono3py": "phono3py",
    "pymatgen": "pymatgen",
    "mattersim": "mattersim",
    "shap": "shap",
    "matplotlib": "matplotlib",
    "mp-api": "mp_api",
    "jarvis-tools": "jarvis",
    "optuna": "optuna",
}


def resolve_import_name(pip_name: str, explicit_import: str | None = None) -> str:
    """Resolve Python import module name from a pip distribution name."""
    if explicit_import:
        return explicit_import.strip()
    key = pip_name.strip().lower()
    if key in PACKAGE_IMPORT_MAP:
        return PACKAGE_IMPORT_MAP[key]
    return pip_name.strip().replace("-", "_")


def probe_python_package(pip_name: str, import_name: str | None = None) -> dict[str, Any]:
    """Probe whether a Python package is importable without executing heavy top-level imports."""
    mod_name = resolve_import_name(pip_name, import_name)
    spec = None
    try:
        spec = importlib.util.find_spec(mod_name)
    except Exception:
        spec = None

    installed = spec is not None
    version = None
    if installed:
        for dist_candidate in (pip_name, mod_name):
            try:
                version = importlib.metadata.version(dist_candidate)
                break
            except Exception:
                continue
        if version is None:
            version = "installed"
    return {
        "name": pip_name,
        "pip": pip_name,
        "import_name": mod_name,
        "installed": installed,
        "version": version,
    }


def probe_tier3_tool(item: dict[str, Any]) -> dict[str, Any]:
    """Probe a Tier-3 licensed or HPC-managed external binary + required environment variables."""
    name = str(item.get("name", "")).strip()
    binary = str(item.get("binary", "") or "").strip()
    env_vars = [str(v).strip() for v in (item.get("env_vars") or []) if str(v).strip()]
    notes = str(item.get("notes", "") or "").strip()

    binary_path = shutil.which(binary) if binary else None
    env_status = {v: bool(os.environ.get(v, "").strip()) for v in env_vars}
    missing_env_vars = [v for v, ok in env_status.items() if not ok]

    # A path variable like VASP_POTCAR_ROOT or QE_UPF_DIR must be set even if binary is on PATH.
    required_path_vars = [v for v in env_vars if v.endswith(("_ROOT", "_DIR", "_PATH"))]
    path_vars_ok = all(env_status.get(v, False) for v in required_path_vars)

    cmd_vars = [v for v in env_vars if v not in required_path_vars]
    has_executable = bool(binary_path) or any(env_status.get(v, False) for v in cmd_vars)
    ready = has_executable and path_vars_ok

    return {
        "tier": "tier3",
        "name": name,
        "binary": binary,
        "binary_path": binary_path,
        "env_vars": env_vars,
        "env_status": env_status,
        "missing_env_vars": missing_env_vars,
        "ready": ready,
        "notes": notes,
    }


def probe_environment(recipe: dict[str, Any] | None = None) -> dict[str, Any]:
    """Probe the current Python/OS environment globally or against a specific recipe YAML."""
    deps = (recipe or {}).get("dependencies") or {}
    recipe_name = ((recipe or {}).get("metadata") or {}).get("name")

    core_pkgs = list(deps.get("tier1_python_core") or DEFAULT_CORE_PACKAGES)
    domain_pkgs = [p for p in (deps.get("tier1_python_domain") or []) if p not in core_pkgs]
    tier2_items = list(deps.get("tier2_mlip_and_open_tools") or [])
    tier3_items = list(deps.get("tier3_external_licensed_or_hpc") or [])

    ready: list[dict[str, Any]] = []
    auto_tier1: list[dict[str, Any]] = []
    confirm_tier2: list[dict[str, Any]] = []
    manual_tier3: list[dict[str, Any]] = []

    core_missing = 0
    for scope, pkg_list in (("core", core_pkgs), ("domain", domain_pkgs)):
        for pkg in pkg_list:
            info = probe_python_package(str(pkg))
            entry = {
                "tier": "tier1",
                "scope": scope,
                "name": info["name"],
                "pip": info["pip"],
                "import_name": info["import_name"],
                "version": info["version"],
            }
            if info["installed"]:
                ready.append(entry)
            else:
                if scope == "core":
                    core_missing += 1
                auto_tier1.append(entry)

    for item in tier2_items:
        name = str(item.get("name", "")).strip()
        pip_pkg = str(item.get("pip", "") or "").strip()
        imp_name = str(item.get("import_name", "") or "").strip()
        approx_size = str(item.get("approx_size", "unknown") or "unknown").strip()
        notes = str(item.get("notes", "") or "").strip()

        installed = False
        version = None
        if imp_name or pip_pkg:
            pinfo = probe_python_package(pip_pkg or name, imp_name or None)
            installed = pinfo["installed"]
            version = pinfo["version"]

        entry = {
            "tier": "tier2",
            "name": name,
            "pip": pip_pkg,
            "import_name": imp_name,
            "approx_size": approx_size,
            "notes": notes,
            "version": version,
            "install_cmd": f"pip install {pip_pkg}" if pip_pkg else "manual install from upstream repo",
        }
        if installed:
            ready.append(entry)
        else:
            confirm_tier2.append(entry)

    for item in tier3_items:
        t3 = probe_tier3_tool(item)
        if t3["ready"]:
            ready.append(t3)
        else:
            manual_tier3.append(t3)

    return {
        "python_version": sys.version.split()[0],
        "python_executable": sys.executable,
        "platform": platform.system(),
        "recipe_name": recipe_name,
        "core_ready": core_missing == 0,
        "tier1_ready": len(auto_tier1) == 0,
        "ready": ready,
        "auto_installable_tier1": auto_tier1,
        "confirm_install_tier2": confirm_tier2,
        "manual_config_tier3": manual_tier3,
        "summary": {
            "ready_count": len(ready),
            "tier1_missing_count": len(auto_tier1),
            "tier2_missing_count": len(confirm_tier2),
            "tier3_missing_count": len(manual_tier3),
        },
    }


def venv_python_path(venv_dir: Path) -> Path:
    """Return the platform-appropriate Python executable inside a virtual environment."""
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def install_tier1_python(
    packages: list[str],
    venv_dir: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install lightweight Tier-1 Python packages into an optional isolated venv."""
    clean_pkgs = [str(p).strip() for p in packages if str(p).strip()]
    if not clean_pkgs:
        return {
            "executed": False,
            "dry_run": dry_run,
            "venv_dir": str(venv_dir) if venv_dir else None,
            "target_python": str(venv_python_path(venv_dir)) if venv_dir else sys.executable,
            "packages": [],
            "commands": [],
            "message": "All Tier-1 Python dependencies are already satisfied.",
        }

    commands: list[list[str]] = []
    if venv_dir is not None:
        vdir = Path(venv_dir).resolve()
        target_py = venv_python_path(vdir)
        if not target_py.exists():
            commands.append([sys.executable, "-m", "venv", str(vdir)])
    else:
        vdir = None
        target_py = Path(sys.executable)

    commands.append([str(target_py), "-m", "pip", "install", *clean_pkgs])

    if not dry_run:
        for cmd in commands:
            subprocess.run(cmd, check=True)

    return {
        "executed": not dry_run,
        "dry_run": dry_run,
        "venv_dir": str(vdir) if vdir else None,
        "target_python": str(target_py),
        "packages": clean_pkgs,
        "commands": commands,
        "shell_commands": [shlex.join(c) for c in commands],
    }


def install_tier2_tools(
    items: list[dict[str, Any]],
    venv_dir: Path | None = None,
    confirmed: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install heavy Tier-2 MLIP packages ONLY when explicitly confirmed by the user."""
    if not confirmed:
        raise PermissionError(
            "Safety gate: refusing to download/install heavy Tier-2 MLIP/weight packages without "
            "explicit user consent (--confirm-heavy)."
        )

    pip_pkgs: list[str] = []
    manual_source_tools: list[dict[str, Any]] = []
    for item in items:
        pip_name = str(item.get("pip", "") or "").strip()
        if pip_name:
            pip_pkgs.append(pip_name)
        else:
            manual_source_tools.append(
                {
                    "name": item.get("name", "unknown"),
                    "approx_size": item.get("approx_size", "unknown"),
                    "notes": item.get("notes", ""),
                }
            )

    res = install_tier1_python(pip_pkgs, venv_dir=venv_dir, dry_run=dry_run)
    res["tier"] = "tier2"
    res["confirmed"] = True
    res["manual_source_tools"] = manual_source_tools
    return res


def render_tier3_env_template(
    tier3_items: list[dict[str, Any]],
    recipe_name: str | None = None,
) -> str:
    """Render a ready-to-edit POSIX shell environment template for Tier-3 DFT/HPC tools."""
    lines = [
        "#!/bin/sh",
        f"# universal-hts Tier-3 DFT / HPC environment template (recipe: {recipe_name or 'generic'})",
        "# Fill in your licensed binary commands and pseudopotential roots, then run:",
        "#   source <this_file>",
        "",
    ]
    seen_vars: set[str] = set()
    if not tier3_items:
        lines.append("# No missing Tier-3 external tools detected for this recipe.")
        return "\n".join(lines) + "\n"

    for item in tier3_items:
        lines.append(f"# Tool: {item.get('name', 'unknown')} — {item.get('notes', '')}")
        if item.get("binary_path"):
            lines.append(f"#   Detected binary on PATH: {item['binary_path']}")
        for var in item.get("env_vars") or []:
            if var in seen_vars:
                continue
            seen_vars.add(var)
            cur = os.environ.get(var, "").strip()
            if cur:
                lines.append(f'export {var}="{cur}"')
            elif var.endswith("_CMD"):
                default_bin = item.get("binary") or "mpirun -np 16 <binary>"
                lines.append(f'export {var}="mpirun -np 16 {default_bin}"')
            else:
                lines.append(f'export {var}="/REPLACE/WITH/PATH/TO/{var}"')
        lines.append("")

    lines.append("# Tip: If DFT binaries only exist on a remote Slurm cluster, use:")
    lines.append("#   python3 <skill>/scripts/run_hts.py submit --project <slug> --evaluator <slug>/evaluator.py --num-shards 16")
    return "\n".join(lines) + "\n"


def format_probe_report(report: dict[str, Any]) -> str:
    """Format a human-readable 3-tier dependency table."""
    lines: list[str] = []
    header = f"[universal-hts] Environment Probe (Python {report['python_version']} | {report['platform']})"
    if report.get("recipe_name"):
        header += f" — Recipe: {report['recipe_name']}"
    lines.append(header)

    lines.append("\n1) Ready:")
    if not report["ready"]:
        lines.append("   (none)")
    else:
        for item in report["ready"]:
            if item["tier"] == "tier3":
                detail = item.get("binary_path") or "env configured"
                lines.append(f"   - [OK] {item['name']:18s} ({item['tier']}) — {detail}")
            else:
                lines.append(
                    f"   - [OK] {item['name']:18s} ({item['tier']}, {item.get('version', 'installed')})"
                )

    lines.append("\n2) Missing — Tier 1 (Auto-installable lightweight Python packages):")
    if not report["auto_installable_tier1"]:
        lines.append("   (none — all Tier-1 Python dependencies ready)")
    else:
        for item in report["auto_installable_tier1"]:
            lines.append(
                f"   - [MISSING] {item['name']:18s} (scope={item['scope']}, pip install {item['pip']})"
            )
        lines.append(
            "   -> Run with: --install-python [--venv <project_slug>/.venv]"
        )

    lines.append("\n3) Missing — Tier 2 (Heavy MLIP / model weights — requires explicit user confirmation):")
    if not report["confirm_install_tier2"]:
        lines.append("   (none)")
    else:
        for item in report["confirm_install_tier2"]:
            lines.append(
                f"   - [CONFIRM] {item['name']:18s} ({item['approx_size']}) — {item['install_cmd']} | {item['notes']}"
            )
        lines.append(
            "   -> After user approval, run with: --install-tier2 --confirm-heavy [--venv <project_slug>/.venv]"
        )

    lines.append("\n4) Missing — Tier 3 (Licensed DFT / HPC binaries — manual path or Slurm HPC mode):")
    if not report["manual_config_tier3"]:
        lines.append("   (none)")
    else:
        for item in report["manual_config_tier3"]:
            bstat = f"binary={item['binary_path']}" if item.get("binary_path") else f"binary '{item['binary']}' not in PATH"
            miss_env = ", ".join(item.get("missing_env_vars") or []) or "none"
            lines.append(
                f"   - [MANUAL]  {item['name']:18s} ({bstat}; unset env: {miss_env}) | {item['notes']}"
            )
        lines.append(
            "   -> Generate config template with: --write-env-template hpc_env.sh"
        )

    return "\n".join(lines)
