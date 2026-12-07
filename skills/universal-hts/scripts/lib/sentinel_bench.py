"""Stage 1: Universal sentinel benchmark calibration (Recall, Specificity, MAE, Max Error, HPC cost)."""
from __future__ import annotations

import math
from typing import Any


def compute_sentinel_scoreboard(
    records: list[dict[str, Any]],
    recipe: dict[str, Any],
    total_pool_size: int = 1000,
    parallel_workers: int = 16,
) -> dict[str, Any]:
    """Compute honest classification & regression calibration metrics on Stage 1 sentinels."""
    tp = fp = tn = fn = 0
    abs_errs: list[float] = []
    sq_errs: list[float] = []
    elapsed_list: list[float] = []

    for r in records:
        exp = str(r.get("expected_label", "")).strip().lower()
        pred = str(r.get("pred_label", "")).strip().lower()
        if exp == "positive":
            if pred == "positive":
                tp += 1
            else:
                fn += 1
        elif exp == "negative":
            if pred == "negative":
                tn += 1
            else:
                fp += 1

        t1 = r.get("tier1_score")
        t2 = r.get("target_value")
        if t1 is not None and t2 is not None and math.isfinite(float(t1)) and math.isfinite(float(t2)):
            err = abs(float(t1) - float(t2))
            abs_errs.append(err)
            sq_errs.append(err ** 2)

        el = r.get("elapsed_s")
        if el is not None and math.isfinite(float(el)):
            elapsed_list.append(float(el))

    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    mae = (sum(abs_errs) / len(abs_errs)) if abs_errs else None
    rmse = math.sqrt(sum(sq_errs) / len(sq_errs)) if sq_errs else None
    max_err = max(abs_errs) if abs_errs else None

    mean_s = (sum(elapsed_list) / len(elapsed_list)) if elapsed_list else 0.0
    est_wall_h = (mean_s * total_pool_size) / max(1, parallel_workers) / 3600.0

    sent_cfg = recipe.get("sentinels") or {}
    min_rec = float(sent_cfg.get("min_recall", 0.75))
    min_spec = float(sent_cfg.get("min_specificity", 0.90))
    max_mae = sent_cfg.get("max_proxy_mae")

    gate_issues: list[str] = []
    if (tp + fn) > 0 and recall < min_rec:
        gate_issues.append(f"RECALL_LOW ({recall:.3f} < {min_rec:.3f})")
    if (tn + fp) > 0 and specificity < min_spec:
        gate_issues.append(f"SPECIFICITY_LOW ({specificity:.3f} < {min_spec:.3f})")
    if max_mae is not None and mae is not None and mae > float(max_mae):
        gate_issues.append(f"PROXY_MAE_HIGH ({mae:.4g} > {float(max_mae):.4g})")

    return {
        "n_sentinels": len(records),
        "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "recall": round(recall, 4),
        "specificity": round(specificity, 4),
        "precision": round(precision, 4),
        "f1": round(f1, 4),
        "proxy_vs_dft_mae": round(mae, 4) if mae is not None else None,
        "proxy_vs_dft_rmse": round(rmse, 4) if rmse is not None else None,
        "proxy_vs_dft_max_err": round(max_err, 4) if max_err is not None else None,
        "mean_elapsed_s": round(mean_s, 2),
        "projected_walltime_hours": round(est_wall_h, 2),
        "projection_basis": {"pool_size": total_pool_size, "parallel_workers": parallel_workers},
        "calibration_passed": len(gate_issues) == 0,
        "issues": gate_issues,
    }
