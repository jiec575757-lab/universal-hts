"""Stage 3: Universal hard technical QA gatekeeper driven directly by recipe.yaml."""
from __future__ import annotations

import math
from typing import Any


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"true", "1", "yes", "pass"}


def _to_float(val: Any) -> float:
    try:
        return float(val)
    except Exception:
        return float("nan")


def evaluate_universal_qa(rows: list[dict[str, Any]], recipe: dict[str, Any]) -> dict[str, Any]:
    """Run invariant hard gates (G1-G4) + recipe custom numeric bounds. Returns structured QA report."""
    qa_cfg = recipe["qa_gates"]
    target_key = recipe["funnel"]["target_metric"]
    req_conv = bool(qa_cfg.get("require_all_converged", True))
    min_dmin = float(qa_cfg.get("min_dmin_ratio", 0.75))
    max_strain = float(qa_cfg.get("max_strain_pct", 15.0))
    gray_abs = float(qa_cfg.get("gray_zone_abs", 0.0))
    custom_bounds = qa_cfg.get("custom_numeric_bounds") or {}

    failures: dict[str, list[str]] = {
        "G1_CONVERGENCE": [],
        "G2_FINITE_TARGET": [],
        "G3_NO_COLLISION": [],
        "G4_SAME_PHASE": [],
        "G5_RECIPE_BOUNDS": [],
    }
    gray_zone: list[str] = []

    for r in rows:
        key = f"{r.get('material_id', '?')}_{r.get('formula', '?')}"
        if req_conv and not _to_bool(r.get("all_converged", False)):
            failures["G1_CONVERGENCE"].append(key)

        val = _to_float(r.get(target_key, r.get("target_value")))
        if not math.isfinite(val):
            failures["G2_FINITE_TARGET"].append(f"{key} (missing/NaN {target_key})")
        elif gray_abs > 0.0 and abs(val) <= gray_abs:
            gray_zone.append(f"{key} ({val:+.4g})")

        dmin_ratio = _to_float(r.get("min_dmin_ratio"))
        if math.isfinite(dmin_ratio) and dmin_ratio < min_dmin:
            failures["G3_NO_COLLISION"].append(f"{key} (dmin_ratio={dmin_ratio:.3f} < {min_dmin})")

        strain = _to_float(r.get("max_strain_pct"))
        if math.isfinite(strain) and strain > max_strain:
            failures["G4_SAME_PHASE"].append(f"{key} (strain={strain:.2f}% > {max_strain}%)")

        for col, bounds in custom_bounds.items():
            if not isinstance(bounds, list) or len(bounds) != 2:
                continue
            lo, hi = float(bounds[0]), float(bounds[1])
            cv = _to_float(r.get(col))
            if not math.isfinite(cv) or cv < lo or cv > hi:
                failures["G5_RECIPE_BOUNDS"].append(f"{key} ({col}={cv} outside [{lo}, {hi}])")

    gates = {
        g: {"status": "PASS" if not items else "FAIL", "n_failed": len(items), "examples": items[:10]}
        for g, items in failures.items()
    }
    overall = "PASS" if all(v["status"] == "PASS" for v in gates.values()) else "FAIL"
    return {
        "overall": overall,
        "recipe": recipe["metadata"]["name"],
        "n_materials": len(rows),
        "gates": gates,
        "scientific_audit_notices": {
            "GRAY_ZONE_SMALL_RESPONSE": {"count": len(gray_zone), "examples": gray_zone[:10]},
        },
    }
