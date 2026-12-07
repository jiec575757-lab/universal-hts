"""Stage 1: Universal sentinel benchmark calibration with strict non-empty & labeled-coverage enforcement."""
from __future__ import annotations

import math
from typing import Any


def compute_sentinel_scoreboard(
    records: list[dict[str, Any]],
    recipe: dict[str, Any],
    total_pool_size: int = 1000,
    parallel_workers: int = 16,
    min_positive: int = 1,
    min_negative: int = 1,
) -> dict[str, Any]:
    """Compute honest classification & regression calibration metrics on Stage 1 sentinels.

    Enforces non-empty records, minimum labeled positive AND negative counts, and valid proxy-DFT
    pairs whenever max_proxy_mae is configured (prevents empty/unlabeled sentinels from passing).
    """
    tp = fp = tn = fn = 0
    unlabeled = 0
    failed_runs = 0
    abs_errs: list[float] = []
    sq_errs: list[float] = []
    elapsed_list: list[float] = []

    for r in records:
        if str(r.get("status", "OK")).upper() != "OK" or r.get("all_converged") is False:
            failed_runs += 1

        exp = str(r.get("expected_label", "")).strip().lower()
        pred = str(r.get("pred_label", r.get("label", ""))).strip().lower()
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
        else:
            unlabeled += 1

        t1 = r.get("tier1_score")
        t2 = r.get("target_value")
        try:
            f1_v = float(t1) if t1 is not None and str(t1).strip() != "" else float("nan")
            f2_v = float(t2) if t2 is not None and str(t2).strip() != "" else float("nan")
        except Exception:
            f1_v = f2_v = float("nan")
        if math.isfinite(f1_v) and math.isfinite(f2_v):
            err = abs(f1_v - f2_v)
            abs_errs.append(err)
            sq_errs.append(err ** 2)

        el = r.get("elapsed_s")
        try:
            el_v = float(el) if el is not None and str(el).strip() != "" else float("nan")
        except Exception:
            el_v = float("nan")
        if math.isfinite(el_v):
            elapsed_list.append(el_v)

    n_pos = tp + fn
    n_neg = tn + fp
    recall = tp / n_pos if n_pos > 0 else 0.0
    specificity = tn / n_neg if n_neg > 0 else 0.0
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
    if len(records) == 0:
        gate_issues.append("EMPTY_SENTINEL_SET: at least one positive and one negative sentinel required")
    if n_pos < min_positive:
        gate_issues.append(f"INSUFFICIENT_LABELED_POSITIVES ({n_pos} < {min_positive})")
    if n_neg < min_negative:
        gate_issues.append(f"INSUFFICIENT_LABELED_NEGATIVES ({n_neg} < {min_negative})")
    if failed_runs > 0:
        gate_issues.append(f"SENTINEL_RUN_FAILURES ({failed_runs} unconverged/error runs)")
    if n_pos > 0 and recall < min_rec:
        gate_issues.append(f"RECALL_LOW ({recall:.3f} < {min_rec:.3f})")
    if n_neg > 0 and specificity < min_spec:
        gate_issues.append(f"SPECIFICITY_LOW ({specificity:.3f} < {min_spec:.3f})")
    if max_mae is not None:
        if mae is None:
            gate_issues.append("MISSING_PROXY_VS_DFT_PAIRS: max_proxy_mae is configured but 0 valid pairs evaluated")
        elif mae > float(max_mae):
            gate_issues.append(f"PROXY_MAE_HIGH ({mae:.4g} > {float(max_mae):.4g})")

    return {
        "n_sentinels": len(records),
        "n_labeled_positive": n_pos,
        "n_labeled_negative": n_neg,
        "n_unlabeled": unlabeled,
        "n_failed_runs": failed_runs,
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
