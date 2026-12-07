#!/usr/bin/env python3
"""Render the publication-grade APS/PRL 3-panel cross-morphology benchmark figure for README.md.

Strictly uses verified empirical MatterSim-v1.0.0-5M benchmark measurements archived under
skills/universal-hts/references/literature_cases/*/README.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
UHTS_SCRIPTS = ROOT / "skills" / "universal-hts" / "scripts"
if str(UHTS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(UHTS_SCRIPTS))

from lib.prl_plotting import PALETTE, apply_prl_style, format_formula_latex

# Verified MatterSim-v1.0.0-5M empirical sentinel measurements (all Recall=1.00, Specificity=1.00)
SEKO_2015 = [
    ("CuCl", 0.80, 1.62, "pos", (6, 4)),
    ("AgCl", 1.10, 0.20, "pos", (6, 4)),
    ("PbSe", 2.00, 0.50, "pos", (-25, -4)),
    ("PbTe", 2.20, 0.64, "pos", (6, 2)),
    ("KBr", 3.40, 0.12, "pos", (6, -3)),
    ("ZnS", 27.0, 49.33, "neg", (-22, 4)),
    ("GaAs", 46.0, 31.34, "neg", (6, -8)),
    ("MgO", 53.0, 46.67, "neg", (6, 5)),
    ("Si", 148.0, 105.21, "neg", (6, -5)),
    ("AlN", 285.0, 263.51, "neg", (-22, 2)),
]

NORSKOV_2005 = [
    ("Rh", -0.267, "pos", (6, -8)),
    ("Pt", -0.117, "pos", (-16, 4)),
    ("Pd", -0.045, "pos", (6, 5)),
    ("Cu", +0.371, "neg", (6, 4)),
    ("Au", +0.473, "neg", (6, 4)),
    ("Ag", +0.828, "neg", (-18, 6)),
]

KAHLE_2020 = [
    ("Li3PS4", 0.685, 0.174, "pos", (-12, -13)),
    ("Li3InCl6", 0.845, 0.194, "pos", (6, 4)),
    ("Li3N", 0.362, 0.368, "pos", (7, 3)),
    ("Li2O", 0.329, 0.811, "neg", (-12, -13)),
    ("LiF", 0.408, 0.811, "neg", (7, -4)),
]


def main() -> int:
    apply_prl_style()
    fig, axes = plt.subplots(1, 3, figsize=(7.55, 2.55))
    fig.subplots_adjust(wspace=0.36, left=0.07, right=0.985, top=0.86, bottom=0.20)

    # ---- Panel (a): Seko et al. (PRL 2015) 3D Anharmonic Phonons (kappa_L) ----
    ax = axes[0]
    ax.axhspan(0.05, 5.0, color="#FDECEA", alpha=0.55, zorder=0)
    ax.axhline(5.0, color=PALETTE["amber"], ls="--", lw=0.85, zorder=1)
    ax.axvline(5.0, color=PALETTE["slate"], ls=":", lw=0.65, alpha=0.6, zorder=1)
    grid = np.logspace(-1.2, 2.7, 100)
    ax.plot(grid, grid, "-", color=PALETTE["slate"], lw=0.75, alpha=0.85, zorder=1)
    ax.fill_between(grid, grid / 3.0, grid * 3.0, color=PALETTE["light_gray"], alpha=0.45, zorder=0)

    for fm, ref_v, pred_v, cls, (dx, dy) in SEKO_2015:
        col = PALETTE["red"] if cls == "pos" else PALETTE["navy"]
        mk = "o" if cls == "pos" else "s"
        ax.scatter(ref_v, pred_v, s=26, c=col, marker=mk, edgecolors="white", linewidths=0.45, zorder=4)
        ax.annotate(
            format_formula_latex(fm),
            (ref_v, pred_v),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=6.2,
            color=PALETTE["ink"],
        )

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(0.45, 480)
    ax.set_ylim(0.07, 480)
    ax.set_xlabel(r"Exp. $\kappa_L(300\ \mathrm{K})$ (W/mK)")
    ax.set_ylabel(r"MLIP+Phono3py $\kappa_L$ (W/mK)")
    ax.set_title("(a) 3D Phonons (Seko PRL '15)", loc="left", fontweight="bold", fontsize=7.8)
    ax.text(
        0.04, 0.94, "Recall 1.00 | Spec 1.00\nG0–G6 PASS",
        transform=ax.transAxes, va="top", fontsize=6.1,
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=PALETTE["light_gray"], lw=0.6),
    )

    # ---- Panel (b): Norskov 2005 / Greeley 2006 Catalytic HER Surface Slab Volcano ----
    ax = axes[1]
    ax.axvspan(-0.28, 0.28, color="#E8F5E9", alpha=0.65, zorder=0)
    ax.axvline(0.0, color=PALETTE["slate"], ls=":", lw=0.7, zorder=1)
    ax.axvline(-0.28, color=PALETTE["teal"], ls="--", lw=0.7, alpha=0.8, zorder=1)
    ax.axvline(+0.28, color=PALETTE["teal"], ls="--", lw=0.7, alpha=0.8, zorder=1)

    dg_curve = np.linspace(-0.45, 0.95, 200)
    # Standard Norskov volcano activity envelope: -|dG_H*| / (k_B T ln 10) scaled qualitatively to log10(j0)
    volcano_y = -0.35 - 5.2 * np.abs(dg_curve)
    ax.plot(dg_curve, volcano_y, "-", color=PALETTE["slate"], lw=0.9, alpha=0.8, zorder=2)

    for fm, dg_v, cls, (dx, dy) in NORSKOV_2005:
        col = PALETTE["teal"] if cls == "pos" else PALETTE["navy"]
        mk = "o" if cls == "pos" else "D"
        yv = -0.35 - 5.2 * abs(dg_v)
        ax.scatter(dg_v, yv, s=28, c=col, marker=mk, edgecolors="white", linewidths=0.45, zorder=4)
        ax.annotate(
            format_formula_latex(fm),
            (dg_v, yv),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=6.4,
            color=PALETTE["ink"],
        )

    ax.set_xlim(-0.42, 0.96)
    ax.set_ylim(-5.3, 0.3)
    ax.set_xlabel(r"Calibrated $\Delta G_{\mathrm{H}^*}$ (eV)")
    ax.set_ylabel(r"HER Activity Envelope $\propto -|\Delta G_{\mathrm{H}^*}|$")
    ax.set_title("(b) Surface Slabs (Nørskov '05)", loc="left", fontweight="bold", fontsize=7.8)
    ax.text(
        0.96, 0.94, "Recall 1.00 | Spec 1.00\nMAE 0.04 eV | G7 PASS",
        transform=ax.transAxes, ha="right", va="top", fontsize=6.0,
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=PALETTE["light_gray"], lw=0.6),
    )

    # ---- Panel (c): Kahle EES 2020 Solid-State Electrolyte Multi-T MD + Melting Guard ----
    ax = axes[2]
    ax.axvspan(1.50, 2.05, color="#FDECEA", alpha=0.75, zorder=0)
    ax.fill_between([0.0, 1.50], 0.0, 0.50, color="#E3F2FD", alpha=0.55, zorder=0)
    ax.axhline(0.50, color=PALETTE["amber"], ls="--", lw=0.85, zorder=1)
    ax.axvline(1.50, color=PALETTE["red"], ls="-.", lw=0.9, zorder=1)

    for fm, h_rmsd, ea, cls, (dx, dy) in KAHLE_2020:
        col = PALETTE["red"] if cls == "pos" else PALETTE["navy"]
        mk = "o" if cls == "pos" else "s"
        ax.scatter(h_rmsd, ea, s=28, c=col, marker=mk, edgecolors="white", linewidths=0.45, zorder=4)
        ax.annotate(
            format_formula_latex(fm),
            (h_rmsd, ea),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=6.2,
            color=PALETTE["ink"],
        )

    ax.text(1.76, 0.52, "G8 Melted\nReject Zone", ha="center", va="center", rotation=90, fontsize=6.0, color=PALETTE["red"], fontweight="bold")
    ax.text(1.44, 0.45, "Superionic Solid\nSafe Window", ha="right", va="top", fontsize=5.8, color=PALETTE["navy"])
    ax.set_xlim(0.0, 2.02)
    ax.set_ylim(0.0, 1.02)
    ax.set_xlabel(r"Host Sublattice Max RMSD ($\mathrm{\AA}$)")
    ax.set_ylabel(r"Multi-$T$ MD Barrier $E_a$ (eV)")
    ax.set_title("(c) High-T MD (Kahle EES '20)", loc="left", fontweight="bold", fontsize=7.8)
    ax.text(
        0.04, 0.94, "Recall 1.00 | Spec 1.00\nG8 Solid Guard PASS",
        transform=ax.transAxes, va="top", fontsize=6.0,
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=PALETTE["light_gray"], lw=0.6),
    )

    out_assets = ROOT / "docs" / "assets"
    out_assets.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_assets / "universal_hts_benchmarks.png", dpi=600, bbox_inches="tight", pad_inches=0.06)
    fig.savefig(out_assets / "universal_hts_benchmarks.pdf", bbox_inches="tight", pad_inches=0.06)
    fig.savefig(out_assets / "universal_hts_benchmarks.svg", bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print(f"[render_readme_figures] Saved 3-format PRL benchmark figure -> {out_assets / 'universal_hts_benchmarks.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
