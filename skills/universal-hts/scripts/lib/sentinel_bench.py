"""Stage 1: Universal sentinel benchmark calibration with linear + multi-order log10/Spearman & reference-truth checks."""
from __future__ import annotations

import math
from typing import Any


def _to_float(val: Any) -> float:
    if val is None or str(val).strip() == "":
        return float("nan")
    try:
        return float(val)
    except Exception:
        return float("nan")


def _rankdata(xs: list[float]) -> list[float]:
    """Average-tie rank transform (zero external dependencies)."""
    n = len(xs)
    order = sorted(range(n), key=lambda i: xs[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks


def spearman_rho(xs: list[float], ys: list[float]) -> float | None:
    """Compute Spearman rank correlation coefficient between two finite equal-length series."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    rx = _rankdata(xs)
    ry = _rankdata(ys)
    mx = sum(rx) / len(rx)
    my = sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx == 0.0 or dy == 0.0:
        return None
    return num / (dx * dy)


def _pair_metrics(xs: list[float], ys: list[float]) -> dict[str, float | int | None]:
    """Compute linear MAE/RMSE/MaxErr + multi-order log10 MAE + Spearman rho for paired series."""
    if not xs:
        return {
            "n_pairs": 0,
            "mae": None,
            "mean_bias": None,
            "rmse": None,
            "max_err": None,
            "log10_mae": None,
            "factor_err": None,
            "spearman_rho": None,
        }
    abs_errs = [abs(a - b) for a, b in zip(xs, ys)]
    signed_errs = [a - b for a, b in zip(xs, ys)]
    sq_errs = [(a - b) ** 2 for a, b in zip(xs, ys)]
    mae = sum(abs_errs) / len(abs_errs)
    mean_bias = sum(signed_errs) / len(signed_errs)
    rmse = math.sqrt(sum(sq_errs) / len(sq_errs))
    max_err = max(abs_errs)

    log_errs = [abs(math.log10(a) - math.log10(b)) for a, b in zip(xs, ys) if a > 0.0 and b > 0.0]
    log10_mae = (sum(log_errs) / len(log_errs)) if log_errs else None
    factor_err = (10.0 ** log10_mae) if log10_mae is not None else None
    rho = spearman_rho(xs, ys)
    return {
        "n_pairs": len(xs),
        "mae": round(mae, 4),
        "mean_bias": round(mean_bias, 4),
        "rmse": round(rmse, 4),
        "max_err": round(max_err, 4),
        "log10_mae": round(log10_mae, 4) if log10_mae is not None else None,
        "factor_err": round(factor_err, 4) if factor_err is not None else None,
        "spearman_rho": round(rho, 4) if rho is not None else None,
    }


def compute_sentinel_scoreboard(
    records: list[dict[str, Any]],
    recipe: dict[str, Any],
    total_pool_size: int = 1000,
    parallel_workers: int = 16,
    min_positive: int = 1,
    min_negative: int = 1,
) -> dict[str, Any]:
    """Compute honest classification & regression calibration metrics on Stage 1 sentinels.

    Supports both:
      - Linear regression gates (`max_proxy_mae`) for bounded signed observables (e.g. dEg in meV), and
      - Multi-order-of-magnitude gates (`max_proxy_log10_mae`, `min_spearman_rho`) for positive
        spanning observables (e.g. lattice thermal conductivity kappa_L or ionic conductivity sigma),
      - Optional external literature/experimental truth validation (`reference_value` column) via
        `max_ref_log10_mae` and `min_ref_spearman_rho`.
    """
    tp = fp = tn = fn = 0
    unlabeled = 0
    failed_runs = 0
    t1_vals: list[float] = []
    t2_vals_for_t1: list[float] = []
    t2_vals_for_ref: list[float] = []
    ref_vals: list[float] = []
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

        f1_v = _to_float(r.get("tier1_score"))
        f2_v = _to_float(r.get("target_value"))
        ref_v = _to_float(r.get("reference_value"))

        if math.isfinite(f1_v) and math.isfinite(f2_v):
            t1_vals.append(f1_v)
            t2_vals_for_t1.append(f2_v)
        if math.isfinite(f2_v) and math.isfinite(ref_v):
            t2_vals_for_ref.append(f2_v)
            ref_vals.append(ref_v)

        el_v = _to_float(r.get("elapsed_s"))
        if math.isfinite(el_v):
            elapsed_list.append(el_v)

    n_pos = tp + fn
    n_neg = tn + fp
    recall = tp / n_pos if n_pos > 0 else 0.0
    specificity = tn / n_neg if n_neg > 0 else 0.0
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    proxy_stats = _pair_metrics(t1_vals, t2_vals_for_t1)
    ref_stats = _pair_metrics(t2_vals_for_ref, ref_vals)

    mean_s = (sum(elapsed_list) / len(elapsed_list)) if elapsed_list else 0.0
    est_wall_h = (mean_s * total_pool_size) / max(1, parallel_workers) / 3600.0

    sent_cfg = recipe.get("sentinels") or {}
    min_rec = float(sent_cfg.get("min_recall", 0.75))
    min_spec = float(sent_cfg.get("min_specificity", 0.90))
    max_mae = sent_cfg.get("max_proxy_mae")
    max_log10_mae = sent_cfg.get("max_proxy_log10_mae")
    min_rho = sent_cfg.get("min_spearman_rho")
    max_ref_log10_mae = sent_cfg.get("max_ref_log10_mae")
    min_ref_rho = sent_cfg.get("min_ref_spearman_rho")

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
        if proxy_stats["mae"] is None:
            gate_issues.append("MISSING_PROXY_VS_DFT_PAIRS: max_proxy_mae is configured but 0 valid pairs evaluated")
        elif float(proxy_stats["mae"]) > float(max_mae):
            gate_issues.append(f"PROXY_MAE_HIGH ({proxy_stats['mae']:.4g} > {float(max_mae):.4g})")

    if max_log10_mae is not None:
        if proxy_stats["log10_mae"] is None:
            gate_issues.append("MISSING_POSITIVE_LOG10_PAIRS: max_proxy_log10_mae configured but 0 positive pairs")
        elif float(proxy_stats["log10_mae"]) > float(max_log10_mae):
            gate_issues.append(f"PROXY_LOG10_MAE_HIGH ({proxy_stats['log10_mae']:.4g} > {float(max_log10_mae):.4g})")

    if min_rho is not None:
        if proxy_stats["spearman_rho"] is None:
            gate_issues.append("MISSING_SPEARMAN_PAIRS: min_spearman_rho configured but <3 valid pairs")
        elif float(proxy_stats["spearman_rho"]) < float(min_rho):
            gate_issues.append(f"PROXY_SPEARMAN_LOW ({proxy_stats['spearman_rho']:.4g} < {float(min_rho):.4g})")

    if max_ref_log10_mae is not None and ref_stats["n_pairs"] > 0:
        if ref_stats["log10_mae"] is None or float(ref_stats["log10_mae"]) > float(max_ref_log10_mae):
            gate_issues.append(f"REF_LOG10_MAE_HIGH ({ref_stats['log10_mae']} > {float(max_ref_log10_mae):.4g})")

    if min_ref_rho is not None and ref_stats["n_pairs"] > 0:
        if ref_stats["spearman_rho"] is None or float(ref_stats["spearman_rho"]) < float(min_ref_rho):
            gate_issues.append(f"REF_SPEARMAN_LOW ({ref_stats['spearman_rho']} < {float(min_ref_rho):.4g})")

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
        "proxy_vs_dft_mae": proxy_stats["mae"],
        "proxy_vs_dft_bias": proxy_stats["mean_bias"],
        "proxy_vs_dft_rmse": proxy_stats["rmse"],
        "proxy_vs_dft_max_err": proxy_stats["max_err"],
        "proxy_vs_dft_log10_mae": proxy_stats["log10_mae"],
        "proxy_vs_dft_factor_err": proxy_stats["factor_err"],
        "proxy_vs_dft_spearman_rho": proxy_stats["spearman_rho"],
        "tier2_vs_ref_n_pairs": ref_stats["n_pairs"],
        "tier2_vs_ref_mae": ref_stats["mae"],
        "tier2_vs_ref_bias": ref_stats["mean_bias"],
        "tier2_vs_ref_log10_mae": ref_stats["log10_mae"],
        "tier2_vs_ref_factor_err": ref_stats["factor_err"],
        "tier2_vs_ref_spearman_rho": ref_stats["spearman_rho"],
        "mean_elapsed_s": round(mean_s, 2),
        "projected_walltime_hours": round(est_wall_h, 2),
        "projection_basis": {"pool_size": total_pool_size, "parallel_workers": parallel_workers},
        "calibration_passed": len(gate_issues) == 0,
        "issues": gate_issues,
    }
