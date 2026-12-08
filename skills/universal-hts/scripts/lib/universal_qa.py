"""Stage 3: Universal hard technical QA gatekeeper with strict missing-field rejection and Tier-1/Tier-2 semantics."""
from __future__ import annotations

import math
from typing import Any


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"true", "1", "yes", "pass"}


def _to_float(val: Any) -> float:
    if val is None or str(val).strip() == "":
        return float("nan")
    try:
        return float(val)
    except Exception:
        return float("nan")


def _is_tier1_cleanly_filtered(row: dict[str, Any]) -> bool:
    """Identify rows legitimately eliminated by the Tier-1 screening gate (not a Tier-2 failure)."""
    lbl = str(row.get("label", "")).strip().lower()
    t2_ran_raw = row.get("tier2_ran")
    t2_ran = _to_bool(t2_ran_raw) if t2_ran_raw is not None and str(t2_ran_raw).strip() != "" else (lbl != "filtered_tier1")
    return (not t2_ran) and lbl == "filtered_tier1" and str(row.get("status", "")).upper() == "OK"


def evaluate_universal_qa(rows: list[dict[str, Any]], recipe: dict[str, Any]) -> dict[str, Any]:
    """Run invariant hard gates (G0-G5) + recipe custom numeric bounds.

    Key semantics:
      - Legitimately Tier-1 filtered rows (tier2_ran=False, label='filtered_tier1', status='OK') are audited
        for Tier-1 convergence & structural safety, NOT falsely failed for missing Tier-2 target_value.
      - Missing/NaN `min_dmin_ratio` or `max_strain_pct` ALWAYS fails G3/G4 (never silently skipped!).
      - An empty Tier-2 cohort fails G0_NONEMPTY_TIER2 so vacuous tables cannot return PASS.
    """
    qa_cfg = recipe["qa_gates"]
    funnel_cfg = recipe["funnel"]
    target_key = funnel_cfg["target_metric"]
    pos_thr = float(funnel_cfg.get("positive_threshold", 0.0) or 0.0)
    req_conv = bool(qa_cfg.get("require_all_converged", True))
    min_dmin = float(qa_cfg.get("min_dmin_ratio", 0.75))
    max_strain = float(qa_cfg.get("max_strain_pct", 15.0))
    gray_abs = float(qa_cfg.get("gray_zone_abs", 0.0))
    min_phonon_freq = qa_cfg.get("min_phonon_freq_THz")
    req_no_desorb = bool(qa_cfg.get("require_no_desorption", False))
    max_surf_rms = qa_cfg.get("max_surface_rms_A")
    max_host_rmsd = qa_cfg.get("max_host_rmsd_A")
    polar_gate = qa_cfg.get("polar_branch_gate")
    max_e_hull = qa_cfg.get("max_e_hull_meV_atom")
    custom_bounds = qa_cfg.get("custom_numeric_bounds") or {}

    failures: dict[str, list[str]] = {
        "G0_NONEMPTY_TIER2": [],
        "G1_CONVERGENCE": [],
        "G2_FINITE_TARGET": [],
        "G3_NO_COLLISION": [],
        "G4_SAME_PHASE": [],
        "G5_RECIPE_BOUNDS": [],
    }
    if min_phonon_freq is not None:
        failures["G6_DYNAMIC_STABILITY"] = []
    if req_no_desorb or max_surf_rms is not None:
        failures["G7_ADSORBATE_INTEGRITY"] = []
    if max_host_rmsd is not None:
        failures["G8_HOST_FRAMEWORK_STABILITY"] = []
    if isinstance(polar_gate, dict) and polar_gate.get("enabled", True):
        failures["G9_POLAR_BRANCH_CONTINUITY"] = []
    if max_e_hull is not None:
        failures["G10_THERMODYNAMIC_STABILITY"] = []
    gray_zone: list[str] = []
    tier1_safety_rejects: list[str] = []
    n_tier1_filtered = 0
    n_tier2_evaluated = 0

    for r in rows:
        key = f"{r.get('material_id', '?')}_{r.get('formula', '?')}"
        status = str(r.get("status", "OK")).strip().upper()
        is_t1_filtered = _is_tier1_cleanly_filtered(r)

        # Always require finite structural safety metrics (missing data MUST fail, never silently pass!)
        dmin_ratio = _to_float(r.get("min_dmin_ratio"))
        if not math.isfinite(dmin_ratio):
            failures["G3_NO_COLLISION"].append(f"{key} (MISSING_DMIN_RATIO)")
        elif dmin_ratio < min_dmin:
            if is_t1_filtered:
                tier1_safety_rejects.append(f"{key} (tier1_filtered dmin_ratio={dmin_ratio:.3f} < {min_dmin})")
            else:
                failures["G3_NO_COLLISION"].append(f"{key} (dmin_ratio={dmin_ratio:.3f} < {min_dmin})")

        strain = _to_float(r.get("max_strain_pct"))
        if not math.isfinite(strain):
            failures["G4_SAME_PHASE"].append(f"{key} (MISSING_STRAIN_PCT)")
        elif strain > max_strain:
            if is_t1_filtered:
                tier1_safety_rejects.append(f"{key} (tier1_filtered strain={strain:.2f}% > {max_strain}%)")
            else:
                failures["G4_SAME_PHASE"].append(f"{key} (strain={strain:.2f}% > {max_strain}%)")

        if min_phonon_freq is not None:
            fmin = _to_float(r.get("min_phonon_freq_THz"))
            if not math.isfinite(fmin):
                failures["G6_DYNAMIC_STABILITY"].append(f"{key} (MISSING_MIN_PHONON_FREQ)")
            elif fmin < float(min_phonon_freq):
                failures["G6_DYNAMIC_STABILITY"].append(
                    f"{key} (min_phonon_freq={fmin:.3f} THz < {float(min_phonon_freq)} THz)"
                )

        if req_no_desorb or max_surf_rms is not None:
            if req_no_desorb:
                raw_des = r.get("adsorbate_desorbed")
                if raw_des is None or str(raw_des).strip() == "":
                    failures["G7_ADSORBATE_INTEGRITY"].append(f"{key} (MISSING_ADSORBATE_DESORBED)")
                elif _to_bool(raw_des):
                    if is_t1_filtered:
                        tier1_safety_rejects.append(f"{key} (tier1_filtered ADSORBATE_DESORBED)")
                    else:
                        failures["G7_ADSORBATE_INTEGRITY"].append(f"{key} (ADSORBATE_DESORBED)")
            if max_surf_rms is not None:
                srms = _to_float(r.get("surface_reconstruction_rms_A"))
                if not math.isfinite(srms):
                    failures["G7_ADSORBATE_INTEGRITY"].append(f"{key} (MISSING_SURFACE_RMS)")
                elif srms > float(max_surf_rms):
                    if is_t1_filtered:
                        tier1_safety_rejects.append(
                            f"{key} (tier1_filtered surface_rms={srms:.3f} A > {float(max_surf_rms)} A)"
                        )
                    else:
                        failures["G7_ADSORBATE_INTEGRITY"].append(
                            f"{key} (surface_rms={srms:.3f} A > {float(max_surf_rms)} A)"
                        )

        if max_host_rmsd is not None:
            hrmsd = _to_float(r.get("host_max_rmsd_A"))
            if not math.isfinite(hrmsd):
                failures["G8_HOST_FRAMEWORK_STABILITY"].append(f"{key} (MISSING_HOST_RMSD)")
            elif hrmsd > float(max_host_rmsd):
                failures["G8_HOST_FRAMEWORK_STABILITY"].append(
                    f"{key} (host_rmsd={hrmsd:.3f} A > {float(max_host_rmsd)} A — framework melted/collapsed)"
                )

        if isinstance(polar_gate, dict) and polar_gate.get("enabled", True):
            min_gap = float(polar_gate.get("min_path_gap_eV", 0.01))
            max_jump = polar_gate.get("max_branch_jump_uC_cm2")
            req_cont = bool(polar_gate.get("require_same_branch_continuous", True))
            pgap = _to_float(r.get("path_min_gap_eV"))
            if not is_t1_filtered:
                if not math.isfinite(pgap):
                    failures["G9_POLAR_BRANCH_CONTINUITY"].append(f"{key} (MISSING_PATH_MIN_GAP_EV)")
                elif pgap < min_gap:
                    failures["G9_POLAR_BRANCH_CONTINUITY"].append(
                        f"{key} (metallic_path_gap={pgap:.4f} eV < {min_gap} eV)"
                    )
                if req_cont:
                    raw_cont = r.get("same_branch_continuous")
                    if raw_cont is None or str(raw_cont).strip() == "":
                        failures["G9_POLAR_BRANCH_CONTINUITY"].append(f"{key} (MISSING_SAME_BRANCH_CONTINUOUS)")
                    elif not _to_bool(raw_cont):
                        failures["G9_POLAR_BRANCH_CONTINUITY"].append(f"{key} (POLAR_BRANCH_DISCONTINUOUS)")
                if max_jump is not None:
                    bjump = _to_float(r.get("branch_max_jump_uC_cm2"))
                    if not math.isfinite(bjump):
                        failures["G9_POLAR_BRANCH_CONTINUITY"].append(f"{key} (MISSING_BRANCH_MAX_JUMP)")
                    elif bjump > float(max_jump):
                        failures["G9_POLAR_BRANCH_CONTINUITY"].append(
                            f"{key} (branch_jump={bjump:.2f} > {float(max_jump)} uC/cm^2)"
                        )
            elif math.isfinite(pgap) and pgap < min_gap:
                tier1_safety_rejects.append(f"{key} (tier1_filtered metallic_path_gap={pgap:.4f} eV < {min_gap} eV)")

        if max_e_hull is not None and not is_t1_filtered:
            ehull = _to_float(r.get("e_hull_meV_atom"))
            if not math.isfinite(ehull):
                failures["G10_THERMODYNAMIC_STABILITY"].append(f"{key} (MISSING_E_HULL_MEV_ATOM)")
            elif ehull > float(max_e_hull):
                failures["G10_THERMODYNAMIC_STABILITY"].append(
                    f"{key} (e_hull={ehull:.2f} meV/atom > {float(max_e_hull)} meV/atom)"
                )

        if is_t1_filtered:
            n_tier1_filtered += 1
            if req_conv and not _to_bool(r.get("tier1_converged", r.get("all_converged", False))):
                failures["G1_CONVERGENCE"].append(f"{key} (tier1_unconverged)")
            continue

        # Tier-2 evaluated (or errored) entry
        n_tier2_evaluated += 1
        if status != "OK" or (req_conv and not _to_bool(r.get("all_converged", False))):
            failures["G1_CONVERGENCE"].append(f"{key} (status={status}, conv={r.get('all_converged')})")

        val = _to_float(r.get(target_key, r.get("target_value")))
        if not math.isfinite(val):
            failures["G2_FINITE_TARGET"].append(f"{key} (missing/NaN {target_key})")
        elif gray_abs > 0.0 and abs(val - pos_thr) <= gray_abs:
            gray_zone.append(f"{key} ({val:+.4g}, thr={pos_thr:g})")

        for col, bounds in custom_bounds.items():
            if not isinstance(bounds, list) or len(bounds) != 2:
                continue
            lo, hi = float(bounds[0]), float(bounds[1])
            cv = _to_float(r.get(col))
            if not math.isfinite(cv) or cv < lo or cv > hi:
                failures["G5_RECIPE_BOUNDS"].append(f"{key} ({col}={cv} outside [{lo}, {hi}])")

    if n_tier2_evaluated == 0:
        failures["G0_NONEMPTY_TIER2"].append("ZERO_TIER2_EVALUATED_RECORDS")

    gates = {
        g: {"status": "PASS" if not items else "FAIL", "n_failed": len(items), "examples": items[:10]}
        for g, items in failures.items()
    }
    overall = "PASS" if all(v["status"] == "PASS" for v in gates.values()) else "FAIL"
    return {
        "overall": overall,
        "recipe": recipe["metadata"]["name"],
        "n_materials": len(rows),
        "n_tier1_filtered": n_tier1_filtered,
        "n_tier2_evaluated": n_tier2_evaluated,
        "gates": gates,
        "scientific_audit_notices": {
            "GRAY_ZONE_SMALL_RESPONSE": {"count": len(gray_zone), "examples": gray_zone[:10]},
            "TIER1_REJECTED_SAFETY": {"count": len(tier1_safety_rejects), "examples": tier1_safety_rejects[:10]},
        },
    }
