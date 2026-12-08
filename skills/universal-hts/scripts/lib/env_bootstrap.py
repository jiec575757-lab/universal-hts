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


# ---------------------------------------------------------------------------
# Step 4 (Streamlined 7-Step Workflow): Local Tool & Pre-Trained Model Discovery
# ---------------------------------------------------------------------------

SCREENING_PYTHON_CANDIDATES: list[tuple[str, str, str]] = [
    # (pip_name, import_name, category)
    ("mattersim", "mattersim", "MLIP 通用原子间势"),
    ("mace-torch", "mace", "MLIP 等变原子间势"),
    ("chgnet", "chgnet", "MLIP 含磁矩势函数"),
    ("matgl", "matgl", "MLIP / 图神经网络 (M3GNet/MEGNet)"),
    ("orb-models", "orb_models", "MLIP 通用原子间势"),
    ("alignn", "alignn", "GNN 性质预测模型"),
    ("deepmd-kit", "deepmd", "DeePMD 神经网络势"),
    ("ase", "ase", "原子建模 / 弛豫 / MD / 振动"),
    ("pymatgen", "pymatgen", "晶体结构 / 相图凸包分析"),
    ("spglib", "spglib", "空间群与对称性标准化"),
    ("phonopy", "phonopy", "谐振声子求解器"),
    ("phono3py", "phono3py", "三声子 BTE 热输运求解器"),
    ("mp-api", "mp_api", "Materials Project 官方客户端"),
    ("jarvis-tools", "jarvis", "NIST JARVIS-DFT 数据接口"),
    ("scikit-learn", "sklearn", "机器学习 / Group-CV 建模"),
    ("shap", "shap", "模型特征归因"),
    ("torch", "torch", "PyTorch 深度学习与 GPU 推理"),
    ("optuna", "optuna", "贝叶斯优化 / 主动学习"),
    ("matplotlib", "matplotlib", "APS/PRL 出版级矢量绘图"),
]

EXTERNAL_BINARY_CANDIDATES: list[tuple[str, str]] = [
    ("vasp_std", "VASP 平面波 DFT (标准版)"),
    ("vasp_gam", "VASP 平面波 DFT (Gamma 点)"),
    ("vasp_ncl", "VASP 平面波 DFT (非共线/SOC)"),
    ("pw.x", "Quantum ESPRESSO SCF/弛豫"),
    ("ph.x", "Quantum ESPRESSO 声子"),
    ("lmp", "LAMMPS 分子动力学"),
    ("lmp_mpi", "LAMMPS MPI 并行版"),
    ("network", "Zeo++ 多孔材料/MOF 孔道分析"),
    ("simulate", "RASPA GCMC 吸附模拟"),
    ("lobster", "LOBSTER 轨道成键分析 (-pCOHP)"),
    ("wannier90.x", "Wannier90 紧束缚投影"),
]

MODEL_WEIGHT_EXTENSIONS: set[str] = {
    ".pth", ".pt", ".ckpt", ".model", ".onnx", ".safetensors",
    ".joblib", ".pkl", ".h5", ".pb",
}

_SKIP_SCAN_DIRS: set[str] = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".pytest_cache",
    ".venv", "venv", "site-packages", "dist-packages", ".mypy_cache",
    "Trash", ".local/share/Trash",
}


def _detect_hardware() -> dict[str, Any]:
    """Probe CPU count and available GPU devices quickly (nvidia-smi with torch.cuda fallback)."""
    gpus: list[dict[str, str]] = []
    if shutil.which("nvidia-smi"):
        try:
            proc = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                text=True, capture_output=True, timeout=4,
            )
            if proc.returncode == 0:
                for line in proc.stdout.strip().splitlines():
                    parts = [x.strip() for x in line.split(",")]
                    if parts and parts[0]:
                        gpus.append({
                            "name": parts[0],
                            "memory": parts[1] if len(parts) > 1 else "unknown",
                        })
        except Exception:
            pass
    if not gpus and importlib.util.find_spec("torch") is not None:
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                import torch
                if torch.cuda.is_available():
                    for idx in range(torch.cuda.device_count()):
                        props = torch.cuda.get_device_properties(idx)
                        mem_gb = round(props.total_memory / (1024.0 ** 3), 1)
                        gpus.append({"name": props.name, "memory": f"{mem_gb} GB"})
        except Exception:
            pass
    return {
        "os": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpu_cores": os.cpu_count() or 1,
        "gpus": gpus,
        "has_gpu": len(gpus) > 0,
    }


def _sanitize_path(p: Path) -> str:
    """Replace user home prefix with '~' for clean, privacy-safe reporting."""
    try:
        home = Path.home().resolve()
        rp = p.resolve()
        if str(rp).startswith(str(home)):
            return "~" + str(rp)[len(str(home)):]
        return str(rp)
    except Exception:
        return str(p)


def _infer_model_family(path: Path) -> str:
    low = str(path).lower()
    if "mattersim" in low:
        return "MatterSim MLIP 预训练权重"
    if "mace" in low:
        return "MACE 等变 MLIP 预训练权重"
    if "chgnet" in low:
        return "CHGNet 预训练权重"
    if "matgl" in low or "m3gnet" in low or "megnet" in low:
        return "MatGL / M3GNet 预训练权重"
    if "orb" in low:
        return "Orb MLIP 预训练权重"
    if "alignn" in low:
        return "ALIGNN 图网络模型"
    if "hamgnn" in low:
        return "HamGNN 哈密顿量模型"
    if "deepmd" in low or path.suffix.lower() == ".pb":
        return "DeePMD 势函数模型"
    if path.suffix.lower() in {".joblib", ".pkl"}:
        return "Scikit-learn / 自定义代理模型"
    if path.suffix.lower() == ".onnx":
        return "ONNX 推理模型"
    return "PyTorch / 深度学习预训练模型"


def _is_model_weight_file(fp: Path) -> bool:
    name_low = fp.name.lower()
    if name_low.endswith((".pth.tar", ".pt.tar")):
        return True
    return fp.suffix.lower() in MODEL_WEIGHT_EXTENSIONS


def scan_local_pretrained_models(
    extra_dirs: list[Path] | None = None,
    *,
    max_depth: int = 4,
    max_models: int = 40,
    min_size_kb: float = 10.0,
) -> list[dict[str, Any]]:
    """Scan standard MLIP/ML cache directories, bundled MLIP package weights, and user folders for trained models."""
    home = Path.home()
    roots: list[Path] = [
        home / ".local" / "mattersim",
        home / ".local" / "share" / "mattersim",
        home / ".mattersim",
        home / ".cache" / "mace",
        home / ".cache" / "mattersim",
        home / ".cache" / "chgnet",
        home / ".cache" / "matgl",
        home / ".cache" / "orb",
        home / ".cache" / "torch" / "hub" / "checkpoints",
        home / ".cache" / "huggingface" / "hub",
    ]
    # Also probe bundled pretrained directories inside installed MLIP packages (zero heavy import via find_spec)
    for mod_name, sub_rel in (
        ("chgnet", "pretrained"),
        ("mattersim", "pretrained_models"),
        ("mace", "calculators/foundations_models"),
        ("matgl", "pretrained_models"),
    ):
        try:
            spec = importlib.util.find_spec(mod_name)
            if spec and spec.submodule_search_locations:
                cand = Path(next(iter(spec.submodule_search_locations))) / sub_rel
                if cand.is_dir():
                    roots.append(cand)
        except Exception:
            continue

    for d in (extra_dirs or []):
        if d is not None:
            roots.append(Path(d))

    found: list[dict[str, Any]] = []
    seen_real: set[str] = set()

    for root in roots:
        if not root.exists() or not root.is_dir():
            continue
        root_resolved = root.resolve()
        root_depth = len(root_resolved.parts)

        for dirpath, dirnames, filenames in os.walk(root_resolved):
            cur = Path(dirpath)
            depth = len(cur.parts) - root_depth
            dirnames[:] = [
                dn for dn in dirnames
                if dn not in _SKIP_SCAN_DIRS and not (dn.startswith(".") and depth > 0)
            ]
            if depth >= max_depth:
                dirnames[:] = []

            for fn in sorted(filenames):
                fp = cur / fn
                if not _is_model_weight_file(fp):
                    continue
                try:
                    real_s = str(fp.resolve())
                    if real_s in seen_real:
                        continue
                    size_bytes = fp.stat().st_size
                    if size_bytes < min_size_kb * 1024:
                        continue
                    seen_real.add(real_s)
                    found.append({
                        "name": fp.name,
                        "path": _sanitize_path(fp),
                        "size_mb": round(size_bytes / (1024.0 * 1024.0), 2),
                        "extension": ".pth.tar" if fp.name.lower().endswith(".pth.tar") else fp.suffix.lower(),
                        "family": _infer_model_family(fp),
                    })
                    if len(found) >= max_models:
                        return found
                except Exception:
                    continue
    return found


def discover_local_screening_tools(
    extra_dirs: list[Path] | None = None,
    *,
    recipe: dict[str, Any] | None = None,
    max_depth: int = 4,
) -> dict[str, Any]:
    """Comprehensive Step-4 local discovery: hardware, Python libraries, pre-trained models, DFT binaries & plugins."""
    hardware = _detect_hardware()

    installed_packages: list[dict[str, Any]] = []
    missing_packages: list[str] = []
    for pip_name, imp_name, cat in SCREENING_PYTHON_CANDIDATES:
        info = probe_python_package(pip_name, imp_name)
        if info["installed"]:
            installed_packages.append({
                "name": pip_name,
                "import_name": imp_name,
                "version": info["version"],
                "category": cat,
            })
        else:
            missing_packages.append(pip_name)

    available_binaries: list[dict[str, str]] = []
    for bin_name, desc in EXTERNAL_BINARY_CANDIDATES:
        bp = shutil.which(bin_name)
        if bp:
            available_binaries.append({"name": bin_name, "path": bp, "description": desc})

    pretrained_models = scan_local_pretrained_models(extra_dirs=extra_dirs, max_depth=max_depth)

    # Built-in plugins and verified reference case evaluators shipped with universal-hts
    skill_root = Path(__file__).resolve().parents[2]
    plugins_dir = skill_root / "scripts" / "plugins"
    cases_dir = skill_root / "references" / "literature_cases"
    builtin_plugins = sorted(
        p.stem for p in plugins_dir.glob("*.py") if p.name != "__init__.py"
    ) if plugins_dir.is_dir() else []
    reference_evaluators = sorted(
        p.parent.name for p in cases_dir.glob("*/evaluator.py")
    ) if cases_dir.is_dir() else []

    env_keys = {
        k: bool(os.environ.get(k, "").strip())
        for k in ("MP_API_KEY", "VASP_CMD", "VASP_POTCAR_ROOT", "QE_PW_CMD", "QE_UPF_DIR")
    }

    payload: dict[str, Any] = {
        "hardware": hardware,
        "installed_packages": installed_packages,
        "missing_optional_packages": missing_packages,
        "pretrained_models": pretrained_models,
        "available_binaries": available_binaries,
        "builtin_plugins": builtin_plugins,
        "reference_case_evaluators": reference_evaluators,
        "configured_env_vars": env_keys,
    }
    if recipe is not None:
        payload["recipe_probe"] = probe_environment(recipe)
    return payload


def format_local_tools_inventory(inv: dict[str, Any]) -> str:
    """Format local screening tool & pre-trained model discovery report for terminal display."""
    hw = inv.get("hardware", {})
    gpu_str = ", ".join(f"{g['name']} ({g['memory']})" for g in hw.get("gpus", [])) or "None (CPU only)"
    lines = [
        "=== Universal HTS — Local Screening Tools & Trained Model Discovery ===",
        f"Hardware : CPU={hw.get('cpu_cores')} cores | GPU={gpu_str} | Python={hw.get('python')}",
        "",
        f"1) Installed Screening Libraries & MLIP Frameworks ({len(inv.get('installed_packages', []))}):",
    ]
    for p in inv.get("installed_packages", []):
        lines.append(f"   - [READY] {p['name']:16s} v{str(p['version']):14s} | {p['category']}")

    models = inv.get("pretrained_models", [])
    lines.append(f"\n2) Local Pre-Trained / Cached Models Found ({len(models)}):")
    if not models:
        lines.append("   (none found in standard cache or scanned directories; pass --scan-dir <path> to scan custom model folders)")
    else:
        for m in models[:20]:
            lines.append(f"   - [MODEL] {m['name']:36s} {m['size_mb']:7.2f} MB | {m['family']} | {m['path']}")

    bins = inv.get("available_binaries", [])
    lines.append(f"\n3) Local External Physics / DFT Binaries ({len(bins)}):")
    if not bins:
        lines.append("   (none detected on PATH; use MLIP local workflow or Slurm HPC submission mode)")
    else:
        for b in bins:
            lines.append(f"   - [BIN]   {b['name']:14s} -> {b['path']} ({b['description']})")

    lines.append(
        f"\n4) Reusable Framework Plugins ({len(inv.get('builtin_plugins', []))}) & Verified Case Evaluators ({len(inv.get('reference_case_evaluators', []))}):"
    )
    lines.append(f"   - Plugins : {', '.join(inv.get('builtin_plugins', []))}")
    lines.append(f"   - Cases   : {', '.join(inv.get('reference_case_evaluators', []))}")
    return "\n".join(lines)

