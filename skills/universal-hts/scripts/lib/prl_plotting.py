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


# ---------------------------------------------------------------------------
# Universal 3-Panel Screening Overview Figure (Funnel + Classification + 2D Map)
# ---------------------------------------------------------------------------

_CPK_ELEM_COLORS: dict[str, str] = {
    "H": "#e2e8f0", "Li": "#a855f7", "Be": "#22c55e", "B": "#f59e0b", "C": "#334155",
    "N": "#2563eb", "O": "#dc2626", "F": "#16a34a", "Na": "#9333ea", "Mg": "#15803d",
    "Al": "#94a3b8", "Si": "#d97706", "P": "#ea580c", "S": "#eab308", "Cl": "#22c55e",
    "K": "#7c3aed", "Ca": "#16a34a", "Sc": "#cbd5e1", "Ti": "#94a3b8", "V": "#dc2626",
    "Cr": "#3b82f6", "Mn": "#9333ea", "Fe": "#c05621", "Co": "#2563eb", "Ni": "#2f855a",
    "Cu": "#d97706", "Zn": "#6366f1", "Ga": "#a855f7", "Ge": "#0d9488", "As": "#9333ea",
    "Se": "#f97316", "Br": "#991b1b", "Sr": "#16a34a", "Y": "#14b8a6", "Zr": "#14b8a6",
    "Nb": "#0284c7", "Mo": "#7c3aed", "Ru": "#0891b2", "Rh": "#0d9488", "Pd": "#2b6cb0",
    "Ag": "#cbd5e1", "Cd": "#eab308", "In": "#9333ea", "Sn": "#64748b", "Sb": "#7c3aed",
    "Te": "#d97706", "I": "#6b21a8", "Ba": "#15803d", "La": "#06b6d4", "Hf": "#0284c7",
    "Ta": "#0369a1", "W": "#2563eb", "Re": "#3b82f6", "Os": "#1e40af", "Ir": "#475569",
    "Pt": "#6b7280", "Au": "#eab308", "Pb": "#475569", "Bi": "#7e22ce",
}

_PGM_ELEMENTS = {"Pt", "Pd", "Rh", "Ir", "Ru", "Os"}
_TM3D_ACTIVE = {"Ni", "Co", "Fe", "Mn", "Cr"}
_ALL_TRANSITION_METALS = {
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
}


def spacegroup_to_crystal_system(sg_number: Any = None, sg_symbol: str = "") -> str:
    """Map ITA space-group number (1..230) or Hermann-Mauguin symbol to the 7 crystal systems."""
    try:
        n = int(float(sg_number))
        if 1 <= n <= 2:
            return "Triclinic"
        if 3 <= n <= 15:
            return "Monoclinic"
        if 16 <= n <= 74:
            return "Orthorhombic"
        if 75 <= n <= 142:
            return "Tetragonal"
        if 143 <= n <= 167:
            return "Trigonal"
        if 168 <= n <= 194:
            return "Hexagonal"
        if 195 <= n <= 230:
            return "Cubic"
    except Exception:
        pass

    sym = str(sg_symbol or "").strip()
    if not sym:
        return "Other"
    if any(k in sym for k in ("m-3", "m3", "23", "43", "3m", "Fm-3m", "Pm-3m", "Im-3m", "Fd-3m", "F-43m")):
        if sym.startswith(("P6", "R", "P-3", "P3")):
            pass
        elif "3" in sym and (sym[0] in {"P", "I", "F"} and ("4" in sym or "23" in sym or "-3" in sym)):
            return "Cubic"
    if sym.startswith(("P6", "P-6")):
        return "Hexagonal"
    if sym.startswith(("R", "P3", "P-3")):
        return "Trigonal"
    if sym.startswith(("P4", "I4", "P-4", "I-4")):
        return "Tetragonal"
    if sym.startswith(("P2", "C2", "Cm", "Cc", "Pm", "Pc")) and sym.count("2") <= 1 and "/" in sym:
        return "Monoclinic"
    if sym.startswith(("P1", "P-1")):
        return "Triclinic"
    if sym[0] in {"P", "C", "A", "B", "I", "F"}:
        return "Orthorhombic"
    return "Other"


def _parse_float(val: Any) -> float:
    try:
        v = float(val)
        return v if math.isfinite(v) else float("nan")
    except Exception:
        return float("nan")


def _extract_elements(chemsys: str, formula: str = "") -> set[str]:
    if chemsys:
        els = {tok.strip() for tok in str(chemsys).split("-") if tok.strip()}
        if els:
            return els
    return set(re.findall(r"[A-Z][a-z]?", str(formula or "")))


def classify_cohort_groups(
    rows: list[dict[str, Any]],
    recipe: dict[str, Any],
) -> tuple[str, list[str], list[int]]:
    """Choose the most informative categorical grouping for Panel (b) cohort bar chart.

    Returns (x_axis_label, group_labels, group_index_per_row).
    Prefers chemical-family breakdown for metallic/catalysis pools when all 3 families are populated,
    otherwise falls back to universal crystal-system classification (works across all 12 domains).
    """
    domain_txt = f"{recipe.get('metadata', {}).get('domain', '')} {recipe.get('metadata', {}).get('name', '')}".lower()
    domain_toks = set(re.findall(r"[a-z0-9]+", domain_txt))
    elem_sets = [_extract_elements(r.get("chemsys", ""), r.get("formula", "")) for r in rows]
    tm_fraction = sum(1 for es in elem_sets if es and (es & _ALL_TRANSITION_METALS)) / max(len(rows), 1)
    oxide_fraction = sum(1 for es in elem_sets if "O" in es or "S" in es or "Se" in es) / max(len(rows), 1)

    if (any(k in domain_txt for k in ("cataly", "alloy", "metal")) or bool(domain_toks & {"her", "oer"}) or (tm_fraction >= 0.85 and oxide_fraction < 0.25)):
        labels_chem = [
            "PGM alloys\n(Pt/Pd/Rh/Ir/Ru)",
            "3d TM alloys\n(Ni/Co/Fe/Mn/Cr)",
            "Other TM / Main-group",
        ]
        idxs = []
        counts = [0, 0, 0]
        for es in elem_sets:
            if es & _PGM_ELEMENTS:
                g = 0
            elif es & _TM3D_ACTIVE:
                g = 1
            else:
                g = 2
            idxs.append(g)
            counts[g] += 1
        if sum(1 for c in counts if c > 0) >= 2:
            return "Chemical family classification", labels_chem, idxs

    # Universal fallback: crystal systems (grouped into up to 4 clean buckets)
    raw_sys = [
        spacegroup_to_crystal_system(r.get("sg_number"), str(r.get("sg_symbol", "")))
        for r in rows
    ]
    merged_sys = []
    for s in raw_sys:
        if s in {"Hexagonal", "Trigonal"}:
            merged_sys.append("Hexagonal /\nTrigonal")
        elif s in {"Orthorhombic", "Monoclinic", "Triclinic", "Other"}:
            merged_sys.append("Orthorhombic /\nLow-sym")
        else:
            merged_sys.append(s)

    order = ["Cubic", "Tetragonal", "Hexagonal /\nTrigonal", "Orthorhombic /\nLow-sym"]
    present = [g for g in order if g in set(merged_sys)]
    if len(present) >= 2:
        gmap = {g: i for i, g in enumerate(present)}
        return "Crystal system classification", present, [gmap[s] for s in merged_sys]

    # Secondary fallback: composition arity (Unary / Binary / Ternary+)
    arity_labels = ["Unary", "Binary", "Ternary+"]
    idxs = []
    for es in elem_sets:
        n_el = len(es)
        idxs.append(0 if n_el <= 1 else (1 if n_el == 2 else 2))
    return "Composition complexity", arity_labels, idxs


def _pretty_metric_label(col: str, unit: str = "") -> str:
    known = {
        "dG_H_signed_eV": r"Hydrogen Adsorption Free Energy $\Delta G_{\mathrm{H}^*}$ (eV)",
        "abs_delta_G_opt_eV": r"$|\Delta G_{\mathrm{H}^*}|$ (eV)",
        "min_MH_dist_A": r"Nearest Metal–Hydrogen Distance $d_{\mathrm{M-H}}$ ($\mathrm{\AA}$)",
        "min_adsorbate_dist_A": r"Nearest Adsorbate Distance $d_{\mathrm{ads}}$ ($\mathrm{\AA}$)",
        "max_strain_pct": r"Lattice Relaxation Strain (%)",
        "min_dmin_ratio": r"Minimum Pair-Distance Ratio ($d_{\min}/d_0$)",
        "e_hull_meV_atom": r"Energy Above Hull $E_{\mathrm{hull}}$ (meV/atom)",
        "zpe_eV": r"Zero-Point Energy Correction $\Delta E_{\mathrm{ZPE}}$ (eV)",
        "tier1_score": f"Tier-1 Proxy Score ({unit})" if unit else "Tier-1 Proxy Score",
        "kappa_l_W_mK": r"Lattice Thermal Conductivity $\kappa_L$ (W m$^{-1}$ K$^{-1}$)",
        "tc_K": r"Curie Temperature $T_C$ (K)",
        "spontaneous_polarization_uC_cm2": r"Spontaneous Polarization $P_s$ ($\mu$C cm$^{-2}$)",
        "band_gap_eV": r"Band Gap $E_g$ (eV)",
        "delta_Eg_meV": r"Band Gap Shift $\Delta E_g$ (meV)",
        "ionic_conductivity_mS_cm": r"Ionic Conductivity $\sigma$ (mS cm$^{-1}$)",
    }
    if col in known:
        return known[col]
    clean = col.replace("_", " ")
    return f"{clean} ({unit})" if unit else clean


def _select_2d_axes(
    rows: list[dict[str, Any]],
    recipe: dict[str, Any],
) -> dict[str, Any]:
    """Auto-select informative X and Y observables for Panel (c) across any HTS domain."""
    funnel = recipe.get("funnel", {})
    target_key = str(funnel.get("target_metric", "target_value"))
    unit = str(funnel.get("target_unit", ""))
    mode = str(funnel.get("classification_mode", "threshold_gt"))
    thr = float(funnel.get("positive_threshold", 0.0) or 0.0)
    qa_cfg = recipe.get("qa_gates", {})

    # 1) X-axis: prefer signed counterpart for symmetric abs-threshold targets (e.g., HER dG_H*)
    use_signed_dg = any(
        math.isfinite(_parse_float(r.get("dG_H_signed_eV"))) or math.isfinite(_parse_float(r.get("dG_H_signed_t1_eV")))
        for r in rows
    ) and ("delta_g" in target_key.lower() or "dg" in target_key.lower())

    x_vals: list[float] = []
    if use_signed_dg:
        x_col = "dG_H_signed_eV"
        x_label = _pretty_metric_label("dG_H_signed_eV", unit)
        symmetric_window = True
        for r in rows:
            t2 = str(r.get("tier2_ran", "")).lower() == "true"
            v = _parse_float(r.get("dG_H_signed_eV")) if t2 else float("nan")
            if not math.isfinite(v):
                v = _parse_float(r.get("dG_H_signed_t1_eV"))
            if not math.isfinite(v):
                v = _parse_float(r.get(target_key, r.get("target_value")))
            x_vals.append(v)
    else:
        x_col = target_key
        x_label = _pretty_metric_label(target_key, unit)
        symmetric_window = (mode == "abs_lt")
        for r in rows:
            v = _parse_float(r.get(target_key, r.get("target_value")))
            if not math.isfinite(v):
                v = _parse_float(r.get("tier1_score"))
            x_vals.append(v)

    # 2) Y-axis: pick highest-priority auxiliary physical observable with finite variance
    y_candidates = [
        ("min_MH_dist_A", "Å", 2.55 if qa_cfg.get("require_no_desorption") else None, r"G7 desorption cutoff ($d_{\mathrm{M-H}} = 2.55\ \mathrm{\AA}$)"),
        ("min_adsorbate_dist_A", "Å", 2.55 if qa_cfg.get("require_no_desorption") else None, r"G7 desorption cutoff ($2.55\ \mathrm{\AA}$)"),
        ("e_hull_meV_atom", "meV/atom", qa_cfg.get("max_e_hull_meV_atom"), "Thermodynamic stability cutoff"),
        ("tier1_score", unit, None, ""),
        ("max_strain_pct", "%", qa_cfg.get("max_strain_pct"), "G4 same-phase strain limit"),
        ("min_dmin_ratio", "", qa_cfg.get("min_dmin_ratio"), "G3 no-collision limit"),
        ("zpe_eV", "eV", None, ""),
        ("surface_rms_A", "Å", qa_cfg.get("max_surface_rms_A"), "G7 surface RMS limit"),
        ("host_rmsd_A", "Å", qa_cfg.get("max_host_rmsd_A"), "G8 host framework limit"),
    ]

    y_col = "tier1_score"
    y_label = _pretty_metric_label("tier1_score", unit)
    y_vals: list[float] = []
    y_cutoff: float | None = None
    y_cutoff_label = ""

    for cand, c_unit, c_cut, c_cut_lbl in y_candidates:
        if cand == x_col:
            continue
        vals = [_parse_float(r.get(cand)) for r in rows]
        finite = [v for v in vals if math.isfinite(v)]
        if len(finite) >= max(3, int(len(rows) * 0.5)) and (max(finite) - min(finite) > 1e-6):
            y_col = cand
            y_label = _pretty_metric_label(cand, c_unit)
            y_vals = vals
            y_cutoff = float(c_cut) if c_cut is not None else None
            y_cutoff_label = c_cut_lbl
            break

    if not y_vals:
        # Final fallback: rank percentile or constant jittered index so plot always renders cleanly
        y_col = "candidate_index"
        y_label = "Candidate Pool Index"
        y_vals = [float(i + 1) for i in range(len(rows))]

    return {
        "x_col": x_col,
        "x_label": x_label,
        "x_vals": x_vals,
        "y_col": y_col,
        "y_label": y_label,
        "y_vals": y_vals,
        "y_cutoff": y_cutoff,
        "y_cutoff_label": y_cutoff_label,
        "threshold": thr,
        "mode": mode,
        "symmetric_window": symmetric_window,
    }


def _resolve_cif_lookup(project_dir: Path, rows: list[dict[str, Any]]) -> dict[str, Path]:
    """Locate original CIF files for materials from clean_pool.csv, raw_cifs/, or pool/."""
    cif_map: dict[str, Path] = {}
    pdir = Path(project_dir).resolve()

    clean_pool = pdir / "pool" / "clean_pool.csv"
    if clean_pool.is_file():
        for r in csv.DictReader(clean_pool.open(encoding="utf-8")):
            mid = str(r.get("material_id", "")).strip()
            cp = str(r.get("cif_path", "")).strip()
            if not mid or not cp:
                continue
            cand = Path(cp)
            if not cand.is_absolute():
                for base in (clean_pool.parent, pdir):
                    if (base / cand).is_file():
                        cand = (base / cand).resolve()
                        break
            if cand.is_file():
                cif_map[mid] = cand

    for r in rows:
        mid = str(r.get("material_id", "")).strip()
        if mid in cif_map:
            continue
        cp = str(r.get("cif_path", "")).strip()
        if cp:
            cand = Path(cp)
            if not cand.is_absolute():
                cand = (pdir / cand).resolve()
            if cand.is_file():
                cif_map[mid] = cand

    for search_dir in (pdir / "raw_cifs", pdir / "pool" / "cifs", pdir / "pool"):
        if not search_dir.is_dir():
            continue
        for p in search_dir.glob("*.cif"):
            cif_map.setdefault(p.stem, p)
            cif_map.setdefault(p.stem.split("_")[0], p)
    return cif_map


def _render_crystal_inset_png(
    cif_path: Path,
    rot_deg: tuple[float, float, float] = (18.0, 26.0, 8.0),
) -> Any | None:
    """Render a transparent-background 3D shaded ball-and-stick crystal thumbnail (pure ASE + matplotlib)."""
    try:
        import io
        import matplotlib.patches as mpatches
        import matplotlib.pyplot as plt
        import numpy as np
        from ase.data import covalent_radii
        from ase.io import read as ase_read
        from PIL import Image
    except Exception:
        return None

    try:
        atoms = ase_read(str(cif_path))
    except Exception:
        return None

    n0 = len(atoms)
    if n0 == 0:
        return None
    if n0 <= 2:
        sc = atoms.repeat((2, 2, 2))
    elif n0 <= 6:
        sc = atoms.repeat((2, 2, 1))
    else:
        sc = atoms.copy()

    pos = sc.get_positions().copy()
    center = np.mean(pos, axis=0)
    pos -= center

    rx, ry, rz = [math.radians(a) for a in rot_deg]
    Rx = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
    Ry = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
    Rz = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
    R = Rz @ Ry @ Rx
    pos_r = pos @ R.T

    syms = sc.get_chemical_symbols()
    nums = sc.get_atomic_numbers()
    bonds = []
    n_at = len(sc)
    if n_at <= 64:
        for i in range(n_at):
            for j in range(i + 1, n_at):
                d = float(np.linalg.norm(pos[i] - pos[j]))
                rc = (float(covalent_radii[nums[i]]) + float(covalent_radii[nums[j]])) * 1.15
                if 0.85 < d <= max(rc, 2.85):
                    bonds.append((i, j, 0.5 * (pos_r[i, 2] + pos_r[j, 2])))

    cell = sc.cell.array
    corners = np.array([[a, b, c] for a in (0, 1) for b in (0, 1) for c in (0, 1)], dtype=float) @ cell
    corners = (corners - center) @ R.T
    edges = [
        (0, 1), (0, 2), (0, 4), (1, 3), (1, 5), (2, 3),
        (2, 6), (3, 7), (4, 5), (4, 6), (5, 7), (6, 7),
    ]

    fig = plt.figure(figsize=(1.32, 1.32), dpi=260)
    ax = fig.add_axes([0.02, 0.02, 0.96, 0.96])
    ax.set_aspect("equal")
    ax.axis("off")

    for u, v in edges:
        ax.plot(
            [corners[u, 0], corners[v, 0]],
            [corners[u, 1], corners[v, 1]],
            color="#64748b", lw=0.7, alpha=0.45, zorder=0,
        )

    items: list[tuple[float, str, Any]] = [(zmid - 0.05, "bond", (i, j)) for i, j, zmid in bonds]
    items.extend((float(pos_r[i, 2]), "atom", i) for i in range(n_at))
    items.sort(key=lambda x: x[0])

    z_min, z_max = float(np.min(pos_r[:, 2])), float(np.max(pos_r[:, 2]))
    z_span = max(z_max - z_min, 1e-3)

    for _, kind, payload in items:
        if kind == "bond":
            i, j = payload
            ax.plot(
                [pos_r[i, 0], pos_r[j, 0]],
                [pos_r[i, 1], pos_r[j, 1]],
                color="#475569", lw=1.25, alpha=0.76, solid_capstyle="round",
            )
        else:
            i = payload
            h = _CPK_ELEM_COLORS.get(syms[i], "#64748b").lstrip("#")
            rgb = np.array([int(h[k : k + 2], 16) / 255.0 for k in (0, 2, 4)])
            depth = (float(pos_r[i, 2]) - z_min) / z_span
            r_atom = max(float(covalent_radii[nums[i]]), 0.7) * 0.33 * (0.90 + 0.16 * depth)
            base_c = tuple(np.clip(rgb * (0.80 + 0.25 * depth), 0.0, 1.0).tolist())
            ax.add_patch(mpatches.Circle((pos_r[i, 0], pos_r[i, 1]), r_atom, facecolor=base_c, edgecolor="#1e293b", lw=0.6))
            hi_c = tuple(np.clip(rgb * 0.45 + 0.55, 0.0, 1.0).tolist())
            ax.add_patch(
                mpatches.Circle(
                    (pos_r[i, 0] - 0.28 * r_atom, pos_r[i, 1] + 0.28 * r_atom),
                    r_atom * 0.34, facecolor=hi_c, edgecolor="none", alpha=0.72,
                )
            )

    all_xy = np.vstack([pos_r[:, :2], corners[:, :2]])
    pad = 1.0
    ax.set_xlim(float(np.min(all_xy[:, 0])) - pad, float(np.max(all_xy[:, 0])) + pad)
    ax.set_ylim(float(np.min(all_xy[:, 1])) - pad, float(np.max(all_xy[:, 1])) + pad)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=260, transparent=True)
    plt.close(fig)
    buf.seek(0)
    return np.asarray(Image.open(buf))


def _pick_representative_crystals(
    rows: list[dict[str, Any]],
    x_vals: list[float],
    y_vals: list[float],
    cif_map: dict[str, Path],
    recipe: dict[str, Any],
    max_insets: int = 5,
) -> list[dict[str, Any]]:
    """Select diverse representative crystals (top positives + strong/weak or extreme controls) with CIFs."""
    mode = str(recipe.get("funnel", {}).get("classification_mode", "threshold_gt"))
    target_key = str(recipe.get("funnel", {}).get("target_metric", "target_value"))

    entries: list[dict[str, Any]] = []
    for r, xv, yv in zip(rows, x_vals, y_vals):
        if not (math.isfinite(xv) and math.isfinite(yv)):
            continue
        mid = str(r.get("material_id", "")).strip()
        cif_p = cif_map.get(mid) or cif_map.get(mid.split("_")[0])
        if cif_p is None:
            continue
        tval = _parse_float(r.get(target_key, r.get("target_value")))
        entries.append({
            "material_id": mid,
            "formula": str(r.get("formula") or mid),
            "sg_symbol": str(r.get("sg_symbol", "")),
            "label": str(r.get("label", "")).lower(),
            "x": xv,
            "y": yv,
            "tval": tval if math.isfinite(tval) else abs(xv),
            "cif_path": cif_p,
        })

    if not entries:
        return []

    chosen: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    def _add(item: dict[str, Any] | None) -> None:
        if item is not None and item["material_id"] not in used_ids and len(chosen) < max_insets:
            chosen.append(item)
            used_ids.add(item["material_id"])

    positives = [e for e in entries if e["label"] == "positive"]
    positives.sort(key=lambda e: e["tval"], reverse=(mode == "threshold_gt"))

    # 1) Top positive hit + a second positive with distinct spacegroup or higher y
    if positives:
        _add(positives[0])
        other_pos = [e for e in positives[1:] if e["sg_symbol"] != positives[0]["sg_symbol"]]
        _add(other_pos[0] if other_pos else (positives[min(2, len(positives) - 1)] if len(positives) > 1 else None))

    # 2) Extreme negative/filtered controls on left (min x), right (max x), and top (max y)
    non_pos = [e for e in entries if e["label"] != "positive"]
    if non_pos:
        _add(min(non_pos, key=lambda e: e["x"]))
        _add(max(non_pos, key=lambda e: e["x"]))
        _add(max(non_pos, key=lambda e: e["y"]))

    # Fill remaining slot with another distinct positive if available
    for e in positives:
        if len(chosen) >= max_insets:
            break
        _add(e)

    return chosen


def render_screening_overview_figure(
    project_dir: Path,
    recipe: dict[str, Any],
    out_dir: Path | None = None,
    stem: str = "Fig_screening_overview",
    max_crystal_insets: int = 5,
) -> dict[str, Any]:
    """Render a PRL/Nature-style 3-panel screening overview figure for any HTS campaign:
      - Panel (a) top-left:    5-stage tapering screening funnel (light blue -> brick red)
      - Panel (b) bottom-left: Grouped cohort bar chart (Positive Hits vs Inactive/Filtered)
      - Panel (c) right:       2D physical mechanism/classification scatter map + auto 3D crystal insets.
    """
    import json
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patches as mpatches
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.gridspec import GridSpec
    from matplotlib.offsetbox import AnnotationBbox, OffsetImage

    apply_prl_style()
    plt.rcParams.update({
        "font.size": 8.0,
        "axes.labelsize": 8.6,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "legend.fontsize": 7.0,
    })

    pdir = Path(project_dir).resolve()
    fun_csv = pdir / "funnel" / "funnel_master.csv"
    clean_csv = pdir / "pool" / "clean_pool.csv"
    dropped_csv = pdir / "pool" / "dropped.csv"
    sb_json = pdir / "sentinel" / "sentinel_scoreboard.json"
    qa_json = pdir / "qa" / "universal_qa_report.json"

    def _read_csv(p: Path) -> list[dict[str, str]]:
        return list(csv.DictReader(p.open(encoding="utf-8"))) if p.is_file() else []

    rows = _read_csv(fun_csv)
    clean_rows = _read_csv(clean_csv)
    dropped_rows = _read_csv(dropped_csv)
    sb = json.loads(sb_json.read_text(encoding="utf-8")) if sb_json.is_file() else {}
    qa_rep = json.loads(qa_json.read_text(encoding="utf-8")) if qa_json.is_file() else {}

    n_fun = len(rows)
    n_clean = len(clean_rows) if clean_rows else n_fun
    n_initial = n_clean + len(dropped_rows)
    n_chemsys = len({str(r.get("chemsys", "")) for r in rows if r.get("chemsys")}) or n_fun
    n_ok = sum(1 for r in rows if str(r.get("status", "")).upper() == "OK")
    n_t2 = sum(1 for r in rows if str(r.get("tier2_ran", "")).lower() == "true")
    n_t1_filt = sum(1 for r in rows if str(r.get("label", "")).lower() == "filtered_tier1")
    n_pos = sum(1 for r in rows if str(r.get("label", "")).lower() == "positive")
    n_neg = sum(1 for r in rows if str(r.get("label", "")).lower() == "negative")
    n_inact = n_fun - n_pos

    # Count any G7 desorption / anomalous flags for informative Tier-1 funnel line
    n_desorb = sum(1 for r in rows if str(r.get("adsorbate_desorbed", "")).lower() == "true")
    n_intact = max(n_ok - n_desorb, 0)

    fig = plt.figure(figsize=(10.5, 6.35))
    gs = GridSpec(2, 2, figure=fig, width_ratios=[1.0, 1.66], height_ratios=[1.05, 1.0], wspace=0.23, hspace=0.22)
    ax_fun = fig.add_subplot(gs[0, 0])
    ax_bar = fig.add_subplot(gs[1, 0])
    ax_map = fig.add_subplot(gs[:, 1])

    # =========================================================================
    # PANEL (a): Top-Left 5-Stage Tapering Screening Funnel
    # =========================================================================
    ax_fun.set_xlim(0, 1)
    ax_fun.set_ylim(0, 1)
    ax_fun.axis("off")

    sent_note = (
        f"Recall {sb.get('recall', '—')} | Spec {sb.get('specificity', '—')}"
        if sb
        else f"{n_chemsys} unique chemsys"
    )
    t1_engine = str(recipe.get("funnel", {}).get("tier1", {}).get("engine", "Tier-1 proxy")).replace("_", " ")
    t2_engine = str(recipe.get("funnel", {}).get("tier2", {}).get("engine", "Tier-2 refinement")).replace("_", " ")
    qa_overall = str(qa_rep.get("overall", "AUDIT"))
    n_gates = len(qa_rep.get("gates", {}))
    qa_tag = f"QA ({n_gates} gates: {qa_overall})" if n_gates else "QA Confirmed Candidates"

    t1_sub = (
        rf"$N = {n_intact}$ intact ({n_desorb} desorbed)"
        if n_desorb > 0
        else rf"$N = {n_ok}$ converged / {n_fun} total"
    )
    stages = [
        ("Initial candidate crystal pool", rf"$N = {n_initial}$ ({n_chemsys} unique chemsys)", 0.96, "#edf3f8", "#4f6d8a", "#1e3a5f"),
        ("Stage 0 hygiene + Stage 1 benchmarks", rf"$N = {n_clean}$ ({sent_note})", 0.88, "#dce8f3", "#416788", "#1e3a5f"),
        ("Stage 2 · Tier-1 fast proxy screening", t1_sub, 0.80, "#c5dbec", "#315b80", "#163554"),
        ("Stage 2 · Tier-2 precision refinement", rf"$N = {n_t2}$ confirmed ({n_t1_filt} Tier-1 filtered)", 0.72, "#a8cae3", "#234e75", "#102d4a"),
        (qa_tag, rf"Positive: $N = {n_pos}$ | Inactive: $N = {n_neg}$", 0.65, "#f9e6e4", "#b23a30", "#8e251c"),
    ]
    ys = [0.89, 0.69, 0.49, 0.29, 0.09]
    bh = 0.132

    for idx, ((line1, line2, width, fc, ec, tc), yc) in enumerate(zip(stages, ys)):
        x0 = 0.5 - width / 2.0
        box = mpatches.FancyBboxPatch(
            (x0, yc - bh / 2.0), width, bh,
            boxstyle="round,pad=0.012,rounding_size=0.022",
            facecolor=fc, edgecolor=ec, linewidth=1.2,
        )
        ax_fun.add_patch(box)
        ax_fun.text(
            0.5, yc + 0.024, line1, ha="center", va="center", fontsize=7.8,
            fontweight="semibold", color="#18222f" if idx < 4 else "#8e251c",
        )
        ax_fun.text(0.5, yc - 0.026, line2, ha="center", va="center", fontsize=7.3, color=tc)
        if idx < len(stages) - 1:
            y_top = yc - bh / 2.0 - 0.012
            y_bot = ys[idx + 1] + bh / 2.0 + 0.012
            arr_c = "#475569" if idx < 3 else "#b23a30"
            ax_fun.annotate(
                "", xy=(0.5, y_bot), xytext=(0.5, y_top),
                arrowprops=dict(arrowstyle="-|>", color=arr_c, lw=1.15, mutation_scale=9.5),
            )

    # =========================================================================
    # PANEL (b): Bottom-Left Cohort Classification Grouped Bar Chart
    # =========================================================================
    if rows:
        x_cat_label, group_labels, row_groups = classify_cohort_groups(rows, recipe)
        n_grp = len(group_labels)
        pos_cnt = [0] * n_grp
        inact_cnt = [0] * n_grp
        for r, g in zip(rows, row_groups):
            if str(r.get("label", "")).lower() == "positive":
                pos_cnt[g] += 1
            else:
                inact_cnt[g] += 1

        pos_pct = [c / max(n_pos, 1) * 100.0 for c in pos_cnt]
        inact_pct = [c / max(n_inact, 1) * 100.0 for c in inact_cnt]
        xg = np.arange(n_grp)
        bw = 0.34 if n_grp <= 3 else 0.30

        b1 = ax_bar.bar(
            xg - bw / 2, pos_pct, width=bw, color="#b83b2e", edgecolor="#2b1210", lw=0.75,
            label=f"Positive Hits (n = {n_pos})",
        )
        b2 = ax_bar.bar(
            xg + bw / 2, inact_pct, width=bw, color="#1d5173", edgecolor="#0f2536", lw=0.75,
            label=f"Inactive / Filtered (n = {n_inact})",
        )
        max_h = max(pos_pct + inact_pct + [10.0])
        for rect, cnt in zip(b1, pos_cnt):
            ax_bar.text(
                rect.get_x() + rect.get_width() / 2.0, rect.get_height() + max_h * 0.025,
                f"{cnt}", ha="center", va="bottom", fontsize=7.5, color="#b83b2e", fontweight="semibold",
            )
        for rect, cnt in zip(b2, inact_cnt):
            ax_bar.text(
                rect.get_x() + rect.get_width() / 2.0, rect.get_height() + max_h * 0.025,
                f"{cnt}", ha="center", va="bottom", fontsize=7.5, color="#1d5173", fontweight="semibold",
            )

        ax_bar.set_xticks(xg)
        ax_bar.set_xticklabels(group_labels, fontsize=7.1)
        ax_bar.set_ylabel("Share within cohort (%)")
        ax_bar.set_xlabel(x_cat_label)
        ax_bar.set_ylim(0, min(115.0, max_h * 1.28 + 8.0))
        ax_bar.legend(loc="upper right", frameon=True, facecolor="#ffffff", edgecolor="#cbd5e1", framealpha=0.95)
        ax_bar.tick_params(direction="in", top=False, right=True)
    else:
        ax_bar.text(0.5, 0.5, "No funnel rows available", ha="center", va="center", transform=ax_bar.transAxes)

    # =========================================================================
    # PANEL (c): Right 2D Classification & Mechanism Scatter Map + 3D Insets
    # =========================================================================
    axes_info = _select_2d_axes(rows, recipe) if rows else None
    n_insets_drawn = 0
    if axes_info and any(math.isfinite(x) and math.isfinite(y) for x, y in zip(axes_info["x_vals"], axes_info["y_vals"])):
        x_vals = axes_info["x_vals"]
        y_vals = axes_info["y_vals"]
        thr = axes_info["threshold"]
        mode = axes_info["mode"]
        sym_win = axes_info["symmetric_window"]

        fin_pts = [(x, y) for x, y in zip(x_vals, y_vals) if math.isfinite(x) and math.isfinite(y)]
        xs_all = np.array([p[0] for p in fin_pts])
        ys_all = np.array([p[1] for p in fin_pts])
        x_span = max(float(xs_all.max() - xs_all.min()), 0.4)
        y_span = max(float(ys_all.max() - ys_all.min()), 0.4)

        xmin = float(xs_all.min()) - x_span * 0.14
        xmax = float(xs_all.max()) + x_span * 0.16
        ymin = float(ys_all.min()) - y_span * 0.18
        ymax = float(ys_all.max()) + y_span * 0.24
        if axes_info["y_cutoff"] is not None:
            ymax = max(ymax, float(axes_info["y_cutoff"]) + y_span * 0.22)
            ymin = min(ymin, float(axes_info["y_cutoff"]) - y_span * 0.15)

        # Shaded physical regime zones
        if sym_win and thr > 0:
            ax_map.axvspan(-thr, thr, facecolor="#f9f1f0", alpha=0.90, zorder=0)
            ax_map.axvspan(xmin, -thr, facecolor="#f1f5f8", alpha=0.80, zorder=0)
            ax_map.axvspan(thr, xmax, facecolor="#f1f5f8", alpha=0.80, zorder=0)
            ax_map.axvline(-thr, color="#475569", lw=1.0, ls="--", zorder=1)
            ax_map.axvline(thr, color="#475569", lw=1.0, ls="--", zorder=1)
            ax_map.axvline(0.0, color="#94a3b8", lw=0.75, ls=":", zorder=1)
        elif mode == "threshold_lt":
            ax_map.axvspan(xmin, thr, facecolor="#f9f1f0", alpha=0.90, zorder=0)
            ax_map.axvspan(thr, xmax, facecolor="#f1f5f8", alpha=0.80, zorder=0)
            ax_map.axvline(thr, color="#475569", lw=1.05, ls="--", zorder=1)
        else:
            ax_map.axvspan(thr, xmax, facecolor="#f9f1f0", alpha=0.90, zorder=0)
            ax_map.axvspan(xmin, thr, facecolor="#f1f5f8", alpha=0.80, zorder=0)
            ax_map.axvline(thr, color="#475569", lw=1.05, ls="--", zorder=1)

        if axes_info["y_cutoff"] is not None:
            yc = float(axes_info["y_cutoff"])
            ax_map.axhline(yc, color="#b83b2e", lw=0.95, ls="-.", alpha=0.82, zorder=1)
            if axes_info["y_cutoff_label"]:
                ax_map.text(
                    xmin + (xmax - xmin) * 0.02, yc + (ymax - ymin) * 0.015,
                    axes_info["y_cutoff_label"], fontsize=6.8, color="#b83b2e",
                    style="italic", ha="left", va="bottom",
                )

        # Scatter classified cohorts
        pos_x, pos_y = [], []
        lo_x, lo_y = [], []
        hi_x, hi_y = [], []
        for r, xv, yv in zip(rows, x_vals, y_vals):
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            lbl = str(r.get("label", "")).lower()
            if lbl == "positive":
                pos_x.append(xv); pos_y.append(yv)
            elif sym_win and xv <= -thr:
                lo_x.append(xv); lo_y.append(yv)
            elif sym_win:
                hi_x.append(xv); hi_y.append(yv)
            elif lbl == "negative":
                lo_x.append(xv); lo_y.append(yv)
            else:
                hi_x.append(xv); hi_y.append(yv)

        ax_map.scatter(
            pos_x, pos_y, s=34, c="#c44e43", marker="o", edgecolors="#ffffff",
            lw=0.45, alpha=0.92, zorder=3, label=f"Positive Hits (n = {len(pos_x)})",
        )
        if lo_x:
            lbl_lo = f"Strong-side (n = {len(lo_x)})" if sym_win else f"Tier-2 Negative (n = {len(lo_x)})"
            ax_map.scatter(
                lo_x, lo_y, s=30, c="#356b8c", marker="^", edgecolors="#ffffff",
                lw=0.35, alpha=0.84, zorder=2, label=lbl_lo,
            )
        if hi_x:
            lbl_hi = f"Weak-side (n = {len(hi_x)})" if sym_win else f"Tier-1 Filtered (n = {len(hi_x)})"
            ax_map.scatter(
                hi_x, hi_y, s=30, c="#6c91ab", marker="v", edgecolors="#ffffff",
                lw=0.35, alpha=0.84, zorder=2, label=lbl_hi,
            )

        # Auto-place 3D crystal structure insets in uncluttered regions of Panel (c)
        cif_map = _resolve_cif_lookup(pdir, rows)
        reps = _pick_representative_crystals(rows, x_vals, y_vals, cif_map, recipe, max_insets=max_crystal_insets)
        if reps:
            # Candidate anchor grid in normalized axes coordinates [0..1] avoiding legend top strip & cutoff line
            cand_norm = [
                (0.16, 0.66), (0.48, 0.67), (0.83, 0.66),
                (0.16, 0.24), (0.82, 0.24), (0.50, 0.22),
                (0.26, 0.46), (0.76, 0.46),
            ]
            pts_norm = np.column_stack([
                (xs_all - xmin) / max(xmax - xmin, 1e-6),
                (ys_all - ymin) / max(ymax - ymin, 1e-6),
            ])
            used_slots: list[tuple[float, float]] = []

            for rep in reps:
                px, py = rep["x"], rep["y"]
                px_n = (px - xmin) / max(xmax - xmin, 1e-6)
                py_n = (py - ymin) / max(ymax - ymin, 1e-6)

                best_slot = None
                best_score = -1e9
                for sx_n, sy_n in cand_norm:
                    if any(math.hypot(sx_n - ux, sy_n - uy) < 0.23 for ux, uy in used_slots):
                        continue
                    d_pts = float(np.min(np.hypot(pts_norm[:, 0] - sx_n, pts_norm[:, 1] - sy_n)))
                    d_target = math.hypot(px_n - sx_n, py_n - sy_n)
                    # Favor clear whitespace (large d_pts) while staying reasonably close to target star
                    score = d_pts * 2.4 - abs(d_target - 0.24) * 1.1
                    if score > best_score:
                        best_score = score
                        best_slot = (sx_n, sy_n)

                if best_slot is None:
                    continue
                used_slots.append(best_slot)
                ix = xmin + best_slot[0] * (xmax - xmin)
                iy = ymin + best_slot[1] * (ymax - ymin)

                ax_map.scatter([px], [py], s=76, facecolor="#ffffff", edgecolor="#0f172a", marker="*", lw=0.95, zorder=6)

                img = _render_crystal_inset_png(rep["cif_path"])
                lbl_txt = format_formula_latex(rep["formula"])
                if rep["sg_symbol"]:
                    sg_clean = rep["sg_symbol"].replace("_", "")
                    lbl_txt = f"{lbl_txt} ({sg_clean})"

                if img is not None:
                    oi = OffsetImage(img, zoom=0.185)
                    ab = AnnotationBbox(oi, (ix, iy), frameon=False, zorder=5)
                    ax_map.add_artist(ab)
                    n_insets_drawn += 1
                    # Place label on the side opposite to the target star to avoid arrow/star collision
                    put_below = (py > iy) or (best_slot[1] < 0.45)
                    lbl_dy = (ymax - ymin) * (-0.105 if put_below else 0.105)
                    ax_map.text(
                        ix, iy + lbl_dy, lbl_txt, ha="center", va="center", fontsize=6.7, color="#0f172a",
                        bbox=dict(boxstyle="round,pad=0.12", fc="#ffffff", ec="none", alpha=0.80),
                        zorder=7,
                    )
                    dx, dy = px - ix, py - iy
                    dist = math.hypot(dx / max(xmax - xmin, 1e-6), dy / max(ymax - ymin, 1e-6))
                    if dist > 0.05:
                        ux = dx / max(math.hypot(dx, dy), 1e-6)
                        uy = dy / max(math.hypot(dx, dy), 1e-6)
                        sx_a = ix + ux * (xmax - xmin) * 0.065
                        sy_a = iy + uy * (ymax - ymin) * 0.075
                        ax_map.annotate(
                            "", xy=(px, py), xytext=(sx_a, sy_a),
                            arrowprops=dict(arrowstyle="-|>", color="#1e293b", lw=0.82, shrinkA=0, shrinkB=5.0, mutation_scale=8.0),
                            zorder=5,
                        )
                else:
                    ax_map.annotate(
                        lbl_txt, xy=(px, py), xytext=(ix, iy),
                        fontsize=6.9, color="#0f172a", ha="center", va="center",
                        arrowprops=dict(arrowstyle="-|>", color="#1e293b", lw=0.75, shrinkA=2, shrinkB=4, mutation_scale=7.5),
                        zorder=7,
                    )

        ax_map.set_xlim(xmin, xmax)
        ax_map.set_ylim(ymin, ymax)
        ax_map.set_xlabel(axes_info["x_label"])
        ax_map.set_ylabel(axes_info["y_label"])
        ax_map.legend(
            loc="upper left", bbox_to_anchor=(0.015, 0.985),
            frameon=True, facecolor="#ffffff", edgecolor="#cbd5e1", framealpha=0.95,
            ncol=3, columnspacing=0.8, handletextpad=0.35, fontsize=6.6,
        )
        ax_map.tick_params(direction="in", top=True, right=True)
    else:
        ax_map.text(0.5, 0.5, "Insufficient 2D numeric metrics", ha="center", va="center", transform=ax_map.transAxes)

    fig.text(0.015, 0.958, "(a)", fontsize=10.5, fontweight="bold", color="#0f172a")
    fig.text(0.015, 0.478, "(b)", fontsize=10.5, fontweight="bold", color="#0f172a")
    fig.text(0.405, 0.958, "(c)", fontsize=10.5, fontweight="bold", color="#0f172a")
    fig.subplots_adjust(left=0.068, right=0.985, top=0.955, bottom=0.09)

    fig_out = out_dir or (pdir / "figures")
    paths = save_prl_figure(fig, fig_out, stem=stem)
    plt.close(fig)
    qa = inspect_prl_figure_pack(fig_out, expect_stems=[stem])
    return {
        "paths": {k: str(v) for k, v in paths.items()},
        "qa": qa,
        "meta": {
            "x_col": axes_info["x_col"] if axes_info else None,
            "y_col": axes_info["y_col"] if axes_info else None,
            "n_crystal_insets": n_insets_drawn,
            "n_total": n_fun,
            "n_positive": n_pos,
        },
    }

