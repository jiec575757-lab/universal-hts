"""Stages 4-6: Automatic polymorph switch discovery, cohort statistics, and reviewer-grade audit_log.md."""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any


def discover_polymorph_switches(rows: list[dict[str, Any]], target_key: str) -> list[dict[str, Any]]:
    """Find same-composition polymorph formulas containing BOTH positive and negative phases."""
    by_formula: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        lbl = str(r.get("label", "")).strip().lower()
        if lbl in {"positive", "negative"}:
            by_formula.setdefault(str(r.get("formula", "")), []).append(r)

    switches: list[dict[str, Any]] = []
    for formula, items in sorted(by_formula.items()):
        pos = [x for x in items if str(x.get("label", "")).lower() == "positive"]
        neg = [x for x in items if str(x.get("label", "")).lower() == "negative"]
        if pos and neg:
            def _val(x: dict[str, Any]) -> float:
                try:
                    return float(x.get(target_key, x.get("target_value", "nan")))
                except Exception:
                    return float("nan")

            switches.append({
                "formula": formula,
                "chemsys": items[0].get("chemsys", ""),
                "n_positive": len(pos),
                "n_negative": len(neg),
                "positive_phases": [
                    {"material_id": x.get("material_id"), "sg": x.get("sg_symbol", ""), "value": _val(x)}
                    for x in pos
                ],
                "negative_phases": [
                    {"material_id": x.get("material_id"), "sg": x.get("sg_symbol", ""), "value": _val(x)}
                    for x in neg
                ],
            })
    return switches


def build_scientific_audit(
    rows: list[dict[str, Any]],
    recipe: dict[str, Any],
    qa_report: dict[str, Any] | None = None,
    sentinel_scoreboard: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """Generate structured scientific audit JSON + publication-ready qa/audit_log.md."""
    meta = recipe["metadata"]
    funnel = recipe["funnel"]
    qa_cfg = recipe["qa_gates"]
    desc_cfg = recipe["descriptor"]
    target_key = funnel["target_metric"]
    unit = funnel["target_unit"]
    pos_thr = float(funnel.get("positive_threshold", 0.0) or 0.0)
    gray_abs = float(qa_cfg.get("gray_zone_abs", 0.0))

    label_counts = Counter(str(r.get("label", "unknown")).lower() for r in rows)
    sg_counts = Counter(str(r.get("sg_symbol", "")) for r in rows if str(r.get("label", "")).lower() == "positive")
    chemsys_set = {str(r.get("chemsys", "")) for r in rows if r.get("chemsys")}

    pos_vals: list[float] = []
    neg_vals: list[float] = []
    gray_ids: list[str] = []
    for r in rows:
        try:
            v = float(r.get(target_key, r.get("target_value", "nan")))
        except Exception:
            v = float("nan")
        if not math.isfinite(v):
            continue
        lbl = str(r.get("label", "")).lower()
        if lbl == "positive":
            pos_vals.append(v)
        elif lbl == "negative":
            neg_vals.append(v)
        if gray_abs > 0 and abs(v - pos_thr) <= gray_abs:
            gray_ids.append(f"{r.get('material_id')}_{r.get('formula')} ({v:+.4g} {unit})")

    switches = discover_polymorph_switches(rows, target_key)

    audit_data: dict[str, Any] = {
        "recipe": meta["name"],
        "domain": meta["domain"],
        "target_metric": target_key,
        "target_unit": unit,
        "positive_threshold": pos_thr,
        "n_total": len(rows),
        "n_unique_chemsys": len(chemsys_set),
        "label_counts": dict(label_counts),
        "top_positive_spacegroups": sg_counts.most_common(10),
        "positive_stats": {
            "count": len(pos_vals),
            "min": round(min(pos_vals), 4) if pos_vals else None,
            "max": round(max(pos_vals), 4) if pos_vals else None,
            "mean": round(sum(pos_vals) / len(pos_vals), 4) if pos_vals else None,
        },
        "negative_stats": {
            "count": len(neg_vals),
            "min": round(min(neg_vals), 4) if neg_vals else None,
            "max": round(max(neg_vals), 4) if neg_vals else None,
            "mean": round(sum(neg_vals) / len(neg_vals), 4) if neg_vals else None,
        },
        "polymorph_switches": switches,
        "gray_zone_count": len(gray_ids),
        "gray_zone_examples": gray_ids[:15],
        "required_approximation_audits": list(desc_cfg.get("approximation_audits") or []),
        "qa_overall": (qa_report or {}).get("overall", "NOT_RUN"),
        "sentinel_passed": (sentinel_scoreboard or {}).get("calibration_passed", None),
    }

    md_lines = [
        f"# Independent Scientific Audit Report — `{meta['name']}`",
        "",
        f"- **Domain**: {meta['domain']}",
        f"- **Target Metric**: `{target_key}` ({unit})",
        f"- **Curated Dataset Size**: `N = {len(rows)}` across `{len(chemsys_set)}` unique chemical systems (`chemsys`)",
        f"- **Cohort Breakdown**: `positive = {label_counts.get('positive', 0)}`, `negative = {label_counts.get('negative', 0)}`, `other = {len(rows) - label_counts.get('positive', 0) - label_counts.get('negative', 0)}`",
        f"- **Hard Technical QA Gate (Stage 3)**: **`{audit_data['qa_overall']}`**",
        "",
        "## 1. Sentinel Calibration & Proxy Accuracy Framing (Stage 1)",
    ]
    if sentinel_scoreboard:
        md_lines.extend([
            f"- Recall: `{sentinel_scoreboard.get('recall')}` | Specificity: `{sentinel_scoreboard.get('specificity')}`",
            f"- Proxy vs. DFT MAE: `{sentinel_scoreboard.get('proxy_vs_dft_mae')} {unit}` | Max Error: `{sentinel_scoreboard.get('proxy_vs_dft_max_err')} {unit}`",
            "- Framing Rule: Report exact MAE and worst-case error honestly; position Tier-1 proxy strictly as pre-screening.",
        ])
    else:
        md_lines.append("- *No sentinel scoreboard found yet; run `run_hts.py sentinel` before publication.*")

    md_lines.extend([
        "",
        f"## 2. Same-Composition Polymorph Switches Discovered (`{len(switches)}` formulas)",
    ])
    if switches:
        md_lines.append("| Formula | Positive Phases | Negative Phases |")
        md_lines.append("| :--- | :--- | :--- |")
        for sw in switches[:15]:
            p_str = ", ".join(f"{x['sg'] or x['material_id']} ({x['value']:+.3g})" for x in sw["positive_phases"])
            n_str = ", ".join(f"{x['sg'] or x['material_id']} ({x['value']:+.3g})" for x in sw["negative_phases"])
            md_lines.append(f"| **{sw['formula']}** | {p_str} | {n_str} |")
    else:
        md_lines.append("- No mixed positive/negative polymorph pairs detected in this cohort.")

    thr_expr = f"|{target_key} - {pos_thr:g}| <= {gray_abs} {unit}" if pos_thr != 0.0 else f"|{target_key}| <= {gray_abs} {unit}"
    md_lines.extend([
        "",
        f"## 3. Threshold Gray Zone (`{thr_expr}`)",
        f"- Count in gray zone: **`{len(gray_ids)}`**",
        "- Action: Report sensitivity metrics both with and without gray-zone entries.",
        "",
        "## 4. Mandatory Approximation Boundary Audits (Stage 6)",
    ])
    for item in audit_data["required_approximation_audits"]:
        md_lines.append(f"- [ ] {item}")

    md_lines.extend([
        "",
        "## 5. Companion Skill Handoff (Stages 4–6)",
        f"- **Mechanism Decomposition**: `{recipe['mechanism']['decomposition_method']}`",
        f"- **Leak-Free Descriptor Protocol**: Strict 0 K ground-state features + Nested `StratifiedGroupKFold({desc_cfg.get('group_cv_key', 'chemsys')})` reporting BOTH `ROC-AUC` and `PR-AUC (AP)`.",
    ])

    return audit_data, "\n".join(md_lines) + "\n"
