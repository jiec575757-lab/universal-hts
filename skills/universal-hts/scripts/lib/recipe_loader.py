"""Recipe YAML loader and strict schema validator for universal-hts."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-(.*?))?\}")

REQUIRED_TOP_SECTIONS = {
    "schema_version",
    "metadata",
    "pool",
    "sentinels",
    "funnel",
    "qa_gates",
    "mechanism",
    "descriptor",
    "dependencies",
}

REQUIRED_META_KEYS = {"name", "domain", "description"}
REQUIRED_FUNNEL_KEYS = {"target_metric", "target_unit", "classification_mode", "tier1", "tier2"}
REQUIRED_DEP_KEYS = {
    "tier1_python_core",
    "tier1_python_domain",
    "tier2_mlip_and_open_tools",
    "tier3_external_licensed_or_hpc",
}


def _expand_env(obj: Any) -> Any:
    if isinstance(obj, str):
        def _rep(m: re.Match[str]) -> str:
            return os.environ.get(m.group(1), m.group(2) if m.group(2) is not None else "")
        return os.path.expandvars(_ENV_RE.sub(_rep, obj))
    if isinstance(obj, dict):
        return {k: _expand_env(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_expand_env(v) for v in obj]
    return obj


def validate_recipe_dict(recipe: dict[str, Any], source: str = "<dict>") -> list[str]:
    """Validate a recipe dictionary against the universal-hts v1.0 contract. Returns list of errors."""
    errors: list[str] = []
    if not isinstance(recipe, dict):
        return [f"{source}: root must be a YAML mapping"]

    missing_top = REQUIRED_TOP_SECTIONS - set(recipe.keys())
    if missing_top:
        errors.append(f"{source}: missing top-level sections {sorted(missing_top)}")

    meta = recipe.get("metadata") or {}
    missing_meta = REQUIRED_META_KEYS - set(meta.keys())
    if missing_meta:
        errors.append(f"{source}: metadata missing keys {sorted(missing_meta)}")

    funnel = recipe.get("funnel") or {}
    missing_funnel = REQUIRED_FUNNEL_KEYS - set(funnel.keys())
    if missing_funnel:
        errors.append(f"{source}: funnel missing keys {sorted(missing_funnel)}")
    if funnel.get("classification_mode") not in {"threshold_gt", "threshold_lt", "monotonic_inc", "range"}:
        errors.append(f"{source}: invalid funnel.classification_mode '{funnel.get('classification_mode')}'")

    sent = recipe.get("sentinels") or {}
    if not isinstance(sent.get("benchmarks"), list) or len(sent["benchmarks"]) == 0:
        errors.append(f"{source}: sentinels.benchmarks must be a non-empty list")

    qa = recipe.get("qa_gates") or {}
    for k in ("require_all_converged", "min_dmin_ratio", "max_strain_pct"):
        if k not in qa:
            errors.append(f"{source}: qa_gates missing '{k}'")

    deps = recipe.get("dependencies")
    if not isinstance(deps, dict):
        errors.append(f"{source}: dependencies must be a mapping")
    else:
        missing_dep = REQUIRED_DEP_KEYS - set(deps.keys())
        if missing_dep:
            errors.append(f"{source}: dependencies missing keys {sorted(missing_dep)}")
        for k in ("tier1_python_core", "tier1_python_domain"):
            if k in deps and not isinstance(deps[k], list):
                errors.append(f"{source}: dependencies.{k} must be a list of package names")
        for k in ("tier2_mlip_and_open_tools", "tier3_external_licensed_or_hpc"):
            if k in deps:
                if not isinstance(deps[k], list):
                    errors.append(f"{source}: dependencies.{k} must be a list of tool mappings")
                else:
                    for idx, item in enumerate(deps[k]):
                        if not isinstance(item, dict) or not item.get("name"):
                            errors.append(f"{source}: dependencies.{k}[{idx}] must be a mapping with 'name'")

    return errors


def load_recipe(path: str | Path) -> dict[str, Any]:
    """Load, interpolate env vars, and strictly validate a universal-hts recipe YAML."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Recipe file not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    recipe = _expand_env(raw)
    errs = validate_recipe_dict(recipe, source=str(p))
    if errs:
        raise ValueError("Invalid recipe YAML:\n  - " + "\n  - ".join(errs))
    return recipe
