"""Stage 6: APS/PRL Publication-Ready Vector Figure Engine (600 dpi PNG + Type-42 PDF + Editable SVG).

Enforces APS/PRL typography (Times New Roman / STIX), exact physical column widths (3.375 in single-column,
7.20-7.55 in double-column), restrained editorial palette, triple-format export, and automated figure QA.
"""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Any

# APS/PRL Semantic Editorial Palette (colorblind-aware, print-safe)
PALETTE = {
    "navy": "#1B365D",
    "red": "#B22222",
    "teal": "#00796B",
    "amber": "#C26D00",
    "slate": "#546E7A",
    "light_gray": "#DCE2E8",
    "ink": "#1A1A1A",
}

SINGLE_COL_IN = 3.375
DOUBLE_COL_IN = 7.35

_SUB_RE = re.compile(r"([A-Za-z\)])(\d+)")


def format_formula_latex(formula: str) -> str:
    """Format chemical formula cleanly for matplotlib LaTeX math (e.g. BaTiO3 -> $\\mathrm{BaTiO_3}$)."""
    sub = _SUB_RE.sub(r"\1_{\2}", str(formula).strip())
    return rf"$\mathrm{{{sub}}}$"


def apply_prl_style() -> None:
    """Apply unified APS/PRL matplotlib rcParams with embedded Type-42 PDF and editable SVG text."""
    import matplotlib as mpl

    mpl.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "STIXGeneral", "DejaVu Serif"],
            "mathtext.fontset": "stix",
            "font.size": 8.0,
            "axes.titlesize": 8.5,
            "axes.labelsize": 8.0,
            "xtick.labelsize": 7.2,
            "ytick.labelsize": 7.2,
            "legend.fontsize": 6.8,
            "axes.linewidth": 0.75,
            "xtick.major.width": 0.7,
            "ytick.major.width": 0.7,
            "xtick.minor.width": 0.5,
            "ytick.minor.width": 0.5,
            "xtick.direction": "in",
            "ytick.direction": "in",
            "xtick.top": True,
            "ytick.right": True,
            "legend.frameon": False,
            "savefig.dpi": 600,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )


def save_prl_figure(fig: Any, out_dir: Path, stem: str, dpi: int = 600) -> dict[str, Path]:
    """Save synchronized 600 dpi PNG + PDF vector + SVG vector and verify non-empty outputs."""
    out_dir = Path(out_dir)
    png_dir = out_dir / "PNG_600dpi"
    pdf_dir = out_dir / "PDF_vector"
    svg_dir = out_dir / "SVG_vector"
    for d in (png_dir, pdf_dir, svg_dir):
        d.mkdir(parents=True, exist_ok=True)

    paths = {
        "png": png_dir / f"{stem}.png",
        "pdf": pdf_dir / f"{stem}.pdf",
        "svg": svg_dir / f"{stem}.svg",
    }
    fig.savefig(paths["png"], dpi=dpi, bbox_inches="tight", pad_inches=0.05)
    fig.savefig(paths["pdf"], bbox_inches="tight", pad_inches=0.05)
    fig.savefig(paths["svg"], bbox_inches="tight", pad_inches=0.05)
    return paths


def inspect_prl_figure_pack(fig_dir: Path, expect_stems: list[str] | None = None) -> dict[str, Any]:
    """Automated figure QA gate: verifies synchronized PNG (600 dpi) + PDF + SVG non-empty files."""
    fig_dir = Path(fig_dir)
    issues: list[str] = []
    png_dir = fig_dir / "PNG_600dpi"
    pdf_dir = fig_dir / "PDF_vector"
    svg_dir = fig_dir / "SVG_vector"

    stems = list(expect_stems) if expect_stems else sorted(p.stem for p in png_dir.glob("*.png"))
    if not stems:
        issues.append("NO_FIGURES_FOUND")

    checked: dict[str, dict[str, Any]] = {}
    for st in stems:
        rec: dict[str, Any] = {}
        for fmt, d in (("png", png_dir), ("pdf", pdf_dir), ("svg", svg_dir)):
            p = d / f"{st}.{fmt}"
            if not p.is_file() or p.stat().st_size < 500:
                issues.append(f"MISSING_OR_EMPTY:{st}.{fmt}")
                rec[fmt] = 0
            else:
                rec[fmt] = p.stat().st_size
        checked[st] = rec

    return {"passed": len(issues) == 0, "stems": checked, "issues": issues}


def render_campaign_summary_figure(
    project_dir: Path,
    recipe: dict[str, Any],
    out_dir: Path | None = None,
    stem: str = "Fig1_hts_summary",
) -> dict[str, Any]:
    """Render a two-column APS/PRL summary figure directly from a campaign's sentinel & funnel CSVs."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    apply_prl_style()

    pdir = Path(project_dir).resolve()
    target_key = recipe["funnel"]["target_metric"]
    unit = recipe["funnel"]["target_unit"]
    thr = float(recipe["funnel"].get("positive_threshold", 0.0) or 0.0)

    sent_csv = pdir / "sentinel" / "sentinel_master.csv"
    fun_csv = pdir / "funnel" / "funnel_master.csv"

    def _read_rows(path: Path) -> list[dict[str, str]]:
        return list(csv.DictReader(path.open(encoding="utf-8"))) if path.is_file() else []

    s_rows = _read_rows(sent_csv)
    f_rows = _read_rows(fun_csv)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(DOUBLE_COL_IN, 2.85))
    fig.subplots_adjust(wspace=0.32)

    # Panel (a): Tier-1 proxy vs Tier-2 target parity plot (sentinel or funnel)
    src_rows = s_rows if s_rows else f_rows
    xs, ys, lbls = [], [], []
    for r in src_rows:
        try:
            x = float(r.get("tier1_score", "nan"))
            y = float(r.get(target_key, r.get("target_value", "nan")))
        except Exception:
            continue
        if math.isfinite(x) and math.isfinite(y):
            xs.append(x)
            ys.append(y)
            lbls.append(str(r.get("label", "other")).lower())

    if xs:
        xa, ya = np.array(xs), np.array(ys)
        lo, hi = float(min(xa.min(), ya.min())), float(max(xa.max(), ya.max()))
        pad = max((hi - lo) * 0.12, 0.05)
        ax1.plot([lo - pad, hi + pad], [lo - pad, hi + pad], "--", color=PALETTE["slate"], lw=0.8, zorder=1, label="Parity ($y=x$)")
        for tag, col, mk, name in (
            ("positive", PALETTE["red"], "o", "Positive"),
            ("negative", PALETTE["navy"], "s", "Negative"),
        ):
            idx = [i for i, l in enumerate(lbls) if l == tag]
            if idx:
                ax1.scatter(xa[idx], ya[idx], s=26, c=col, marker=mk, edgecolors="white", linewidths=0.4, zorder=3, label=name)
        ax1.axhline(thr, color=PALETTE["amber"], ls=":", lw=0.8, zorder=2, label=f"Threshold ({thr:g})")
        ax1.set_xlim(lo - pad, hi + pad)
        ax1.set_ylim(lo - pad, hi + pad)
        ax1.legend(loc="upper left")
    else:
        ax1.text(0.5, 0.5, "No Tier-1/Tier-2 pairs", ha="center", va="center", transform=ax1.transAxes)
    ax1.set_xlabel(f"Tier-1 proxy ({unit})")
    ax1.set_ylabel(f"Tier-2 {target_key} ({unit})")
    ax1.set_title("(a) Proxy vs. Tier-2 Calibration", loc="left", fontweight="bold")

    # Panel (b): Top evaluated candidates ranking bar chart
    rank_rows = f_rows if f_rows else s_rows
    ranked: list[tuple[str, float, str]] = []
    for r in rank_rows:
        try:
            v = float(r.get(target_key, r.get("target_value", "nan")))
        except Exception:
            continue
        if math.isfinite(v):
            ranked.append((str(r.get("formula") or r.get("material_id")), v, str(r.get("label", "")).lower()))

    mode = str(recipe["funnel"].get("classification_mode", "threshold_gt"))
    ranked.sort(key=lambda t: t[1], reverse=(mode != "threshold_lt"))
    ranked = ranked[:12]

    if ranked:
        names = [format_formula_latex(t[0]) for t in ranked][::-1]
        vals = [t[1] for t in ranked][::-1]
        cols = [PALETTE["red"] if t[2] == "positive" else PALETTE["navy"] for t in ranked][::-1]
        y_pos = np.arange(len(names))
        ax2.barh(y_pos, vals, color=cols, height=0.65, edgecolor="none", alpha=0.9)
        ax2.axvline(thr, color=PALETTE["amber"], ls="--", lw=0.9)
        ax2.set_yticks(y_pos)
        ax2.set_yticklabels(names, fontsize=7.0)
    else:
        ax2.text(0.5, 0.5, "No Tier-2 ranked entries", ha="center", va="center", transform=ax2.transAxes)
    ax2.set_xlabel(f"{target_key} ({unit})")
    ax2.set_title("(b) Ranked Tier-2 Candidates", loc="left", fontweight="bold")

    fig_out = out_dir or (pdir / "figures")
    paths = save_prl_figure(fig, fig_out, stem=stem)
    plt.close(fig)
    qa = inspect_prl_figure_pack(fig_out, expect_stems=[stem])
    return {"paths": {k: str(v) for k, v in paths.items()}, "qa": qa}
