"""Stage 5: Leak-Free 0 K Physical Descriptor Extraction & Nested chemsys StratifiedGroupKFold Audit.

Anti-Leakage & Scientific Contracts:
  - Uses full periodic-image coordination via `ase.neighborlist.neighbor_list` (NEVER single-image mic=True).
  - Enforces strict `chemsys` grouping in Nested StratifiedGroupKFold and asserts ZERO train/test chemsys overlap.
  - Reports BOTH `ROC-AUC` and `PR-AUC (Average Precision)` side by side (honest under class imbalance).
  - Evaluates strict polymorph separation (`min(Positive) > max(Negative)` + all-pairs ranking accuracy).
  - Explicitly records `input_provenance` (e.g. `strict_0K_static` vs `low_T_single_point`).
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import spglib
from ase import Atoms
from ase.data import atomic_masses, atomic_numbers, covalent_radii
from ase.io import read as ase_read
from ase.neighborlist import neighbor_list


def canonical_chemsys_from_formula_or_atoms(formula: str = "", atoms: Atoms | None = None) -> str:
    if atoms is not None:
        return "-".join(sorted(set(atoms.get_chemical_symbols())))
    import re

    elems = sorted(set(re.findall(r"[A-Z][a-z]?", str(formula))))
    return "-".join(elems)


def compute_periodic_coordination(atoms: Atoms, shell_factor: float = 1.20, cutoff: float = 5.5) -> dict[str, float]:
    """Compute true periodic-image first-shell coordination numbers using ASE neighbor_list.

    Uses per-atom first-shell cutoffs (d <= shell_factor * d_min_i) over full periodic images,
    avoiding both the single-image `mic=True` primitive-cell bug (CN=1) and oversized metal-metal
    covalent-radii false neighbors in ionic crystals (e.g. rocksalt MgO -> exact CN=6, diamond Si -> CN=4).
    """
    n = len(atoms)
    if n == 0:
        return {"mean_cn": 0.0, "min_cn": 0.0, "max_cn": 0.0, "dmin_A": float("nan"), "dmean_nn_A": float("nan")}

    ii, jj, dd = neighbor_list("ijd", atoms, cutoff=cutoff)
    per_atom_dists: list[list[float]] = [[] for _ in range(n)]
    global_min_d = float("inf")

    for i, d in zip(ii, dd):
        if d <= 1e-5:
            continue
        df = float(d)
        per_atom_dists[int(i)].append(df)
        if df < global_min_d:
            global_min_d = df

    cn = np.zeros(n, dtype=float)
    nn_dists: list[float] = []
    for i, dists in enumerate(per_atom_dists):
        if not dists:
            continue
        d0 = min(dists)
        thr = d0 * shell_factor
        shell = [d for d in dists if d <= thr]
        cn[i] = float(len(shell))
        nn_dists.extend(shell)

    return {
        "mean_cn": round(float(np.mean(cn)), 4),
        "min_cn": round(float(np.min(cn)), 4),
        "max_cn": round(float(np.max(cn)), 4),
        "dmin_A": round(global_min_d, 4) if math.isfinite(global_min_d) else float("nan"),
        "dmean_nn_A": round(float(np.mean(nn_dists)), 4) if nn_dists else float("nan"),
    }


def extract_0k_structure_features(atoms: Atoms, symprec: float = 1e-2) -> dict[str, float]:
    """Extract strictly 0 K static crystallographic & chemical descriptors from a crystal structure."""
    nums = np.asarray(atoms.get_atomic_numbers(), dtype=int)
    masses = np.asarray([atomic_masses[z] for z in nums], dtype=float)
    radii = np.asarray([covalent_radii[z] for z in nums], dtype=float)
    vol_pa = abs(float(atoms.get_volume())) / max(len(atoms), 1)
    density = float(np.sum(masses) * 1.6605390666 / max(abs(float(atoms.get_volume())), 1e-6))

    cell = (atoms.cell.array, atoms.get_scaled_positions(), nums)
    ds = spglib.get_symmetry_dataset(cell, symprec=symprec)
    sg_num = int(ds.number) if (ds is not None and hasattr(ds, "number")) else (int(ds["number"]) if ds else 1)
    n_rot = len(ds.rotations) if (ds is not None and hasattr(ds, "rotations")) else (len(ds["rotations"]) if ds else 1)

    cn_info = compute_periodic_coordination(atoms)
    packing_frac = float(np.sum((4.0 / 3.0) * math.pi * (radii ** 3)) / max(abs(float(atoms.get_volume())), 1e-6))

    return {
        "vol_per_atom_A3": round(vol_pa, 4),
        "density_g_cm3": round(density, 4),
        "mean_atomic_mass": round(float(np.mean(masses)), 4),
        "std_atomic_mass": round(float(np.std(masses)), 4),
        "mean_atomic_number": round(float(np.mean(nums)), 4),
        "mean_cov_radius_A": round(float(np.mean(radii)), 4),
        "packing_fraction": round(packing_frac, 4),
        "n_elements": float(len(set(nums.tolist()))),
        "sg_number": float(sg_num),
        "n_sym_ops": float(n_rot),
        "mean_cn": cn_info["mean_cn"],
        "dmin_A": cn_info["dmin_A"],
        "dmean_nn_A": cn_info["dmean_nn_A"],
    }


def evaluate_polymorph_ranking(
    formulas: list[str],
    y_true: np.ndarray,
    scores: np.ndarray,
) -> dict[str, Any]:
    """Strict polymorph audit: both min(Pos) > max(Neg) per formula AND all-pairs accuracy."""
    by_f: dict[str, list[tuple[int, float]]] = {}
    for fm, y, s in zip(formulas, y_true.tolist(), scores.tolist()):
        by_f.setdefault(str(fm), []).append((int(y), float(s)))

    n_switch_formulas = 0
    strict_pass = 0
    total_pairs = 0
    correct_pairs = 0
    details: list[dict[str, Any]] = []

    for fm, items in sorted(by_f.items()):
        pos_s = [s for y, s in items if y == 1]
        neg_s = [s for y, s in items if y == 0]
        if not (pos_s and neg_s):
            continue
        n_switch_formulas += 1
        is_strict = min(pos_s) > max(neg_s)
        if is_strict:
            strict_pass += 1
        p_tot = len(pos_s) * len(neg_s)
        p_ok = sum(1 for ps in pos_s for ns in neg_s if ps > ns)
        total_pairs += p_tot
        correct_pairs += p_ok
        details.append(
            {
                "formula": fm,
                "strict_min_pos_gt_max_neg": is_strict,
                "all_pairs_acc": round(p_ok / max(p_tot, 1), 4),
            }
        )

    return {
        "n_polymorph_switch_formulas": n_switch_formulas,
        "strict_min_pos_gt_max_neg_count": strict_pass,
        "strict_rate": round(strict_pass / n_switch_formulas, 4) if n_switch_formulas > 0 else None,
        "all_pairs_accuracy": round(correct_pairs / total_pairs, 4) if total_pairs > 0 else None,
        "details": details[:20],
    }


def run_leakfree_group_cv(
    records: list[dict[str, Any]],
    feature_cols: list[str],
    label_col: str = "label",
    group_col: str = "chemsys",
    provenance: str = "strict_0K_static",
    n_outer_splits: int = 5,
    n_inner_splits: int = 3,
    random_state: int = 42,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run Nested StratifiedGroupKFold grouped by chemsys, reporting ROC-AUC, PR-AUC (AP), and leakage proof."""
    try:
        import warnings
        from sklearn.ensemble import HistGradientBoostingClassifier
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import average_precision_score, roc_auc_score
        from sklearn.model_selection import StratifiedGroupKFold
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:
        raise RuntimeError(
            "scikit-learn is required for Stage 5 Nested Group-CV. Install via: pip install scikit-learn"
        ) from exc
    warnings.filterwarnings("ignore", message=".*Unknown solver options: iprint.*")

    clean_rows: list[dict[str, Any]] = []
    y_list: list[int] = []
    groups: list[str] = []
    formulas: list[str] = []

    for r in records:
        lbl = str(r.get(label_col, "")).strip().lower()
        if lbl in {"positive", "1", "true", "anti"}:
            y_val = 1
        elif lbl in {"negative", "0", "false", "normal"}:
            y_val = 0
        else:
            continue
        grp = str(r.get(group_col, "")).strip() or canonical_chemsys_from_formula_or_atoms(str(r.get("formula", "")))
        if not grp:
            continue
        clean_rows.append(r)
        y_list.append(y_val)
        groups.append(grp)
        formulas.append(str(r.get("formula", r.get("material_id", ""))))

    y = np.asarray(y_list, dtype=int)
    g_arr = np.asarray(groups, dtype=object)
    n_samples = len(y)
    n_pos = int(np.sum(y == 1))
    n_neg = int(np.sum(y == 0))
    unique_groups = sorted(set(groups))
    pos_groups = {g for g, yv in zip(groups, y_list) if yv == 1}
    neg_groups = {g for g, yv in zip(groups, y_list) if yv == 0}

    if n_pos < 2 or n_neg < 2 or len(pos_groups) < 2 or len(neg_groups) < 2:
        raise ValueError(
            f"Insufficient grouped class coverage for StratifiedGroupKFold: "
            f"pos={n_pos} ({len(pos_groups)} groups), neg={n_neg} ({len(neg_groups)} groups). "
            f"Need >= 2 positive groups and >= 2 negative groups."
        )

    X = np.zeros((n_samples, len(feature_cols)), dtype=float)
    for i, r in enumerate(clean_rows):
        for j, col in enumerate(feature_cols):
            try:
                v = float(r.get(col, "nan"))
            except Exception:
                v = float("nan")
            X[i, j] = v if math.isfinite(v) else np.nan

    k_outer = min(int(n_outer_splits), len(pos_groups), len(neg_groups), len(unique_groups))
    k_outer = max(2, k_outer)

    outer_cv = StratifiedGroupKFold(n_splits=k_outer)
    oof_lin = np.full(n_samples, np.nan, dtype=float)
    oof_gbdt = np.full(n_samples, np.nan, dtype=float)
    fold_ids = np.full(n_samples, -1, dtype=int)

    leakage_violations = 0
    c_grid = [0.05, 0.2, 1.0, 5.0]
    depth_grid = [2, 3]

    for fold_idx, (tr, te) in enumerate(outer_cv.split(X, y, g_arr)):
        tr_groups = set(g_arr[tr].tolist())
        te_groups = set(g_arr[te].tolist())
        if tr_groups & te_groups:
            leakage_violations += 1
        fold_ids[te] = fold_idx

        # Inner StratifiedGroupKFold hyperparameter selection (strictly inside training fold!)
        tr_pos_g = {g for g, yv in zip(g_arr[tr], y[tr]) if yv == 1}
        tr_neg_g = {g for g, yv in zip(g_arr[tr], y[tr]) if yv == 0}
        k_inner = min(int(n_inner_splits), len(tr_pos_g), len(tr_neg_g))

        best_c = 1.0
        if k_inner >= 2:
            best_ap = -1.0
            inner_cv = StratifiedGroupKFold(n_splits=k_inner)
            for c_val in c_grid:
                inner_preds = np.zeros(len(tr), dtype=float)
                valid_inner = True
                for itr, ite in inner_cv.split(X[tr], y[tr], g_arr[tr]):
                    if len(set(y[tr][itr])) < 2:
                        valid_inner = False
                        break
                    pipe = Pipeline(
                        [
                            ("imp", SimpleImputer(strategy="median")),
                            ("sc", StandardScaler()),
                            ("clf", LogisticRegression(C=c_val, max_iter=1000, class_weight="balanced")),
                        ]
                    )
                    pipe.fit(X[tr][itr], y[tr][itr])
                    inner_preds[ite] = pipe.predict_proba(X[tr][ite])[:, 1]
                if valid_inner:
                    ap = float(average_precision_score(y[tr], inner_preds))
                    if ap > best_ap:
                        best_ap = ap
                        best_c = c_val

        lin_pipe = Pipeline(
            [
                ("imp", SimpleImputer(strategy="median")),
                ("sc", StandardScaler()),
                ("clf", LogisticRegression(C=best_c, max_iter=1000, class_weight="balanced")),
            ]
        )
        lin_pipe.fit(X[tr], y[tr])
        oof_lin[te] = lin_pipe.predict_proba(X[te])[:, 1]

        best_depth = depth_grid[0]
        if k_inner >= 2:
            best_ap_g = -1.0
            inner_cv = StratifiedGroupKFold(n_splits=k_inner)
            for d_val in depth_grid:
                inner_preds = np.zeros(len(tr), dtype=float)
                valid_inner = True
                for itr, ite in inner_cv.split(X[tr], y[tr], g_arr[tr]):
                    if len(set(y[tr][itr])) < 2:
                        valid_inner = False
                        break
                    gb = Pipeline(
                        [
                            ("imp", SimpleImputer(strategy="median")),
                            (
                                "clf",
                                HistGradientBoostingClassifier(
                                    max_depth=d_val,
                                    min_samples_leaf=max(1, min(5, len(itr) // 4)),
                                    max_iter=60,
                                    random_state=random_state,
                                ),
                            ),
                        ]
                    )
                    gb.fit(X[tr][itr], y[tr][itr])
                    inner_preds[ite] = gb.predict_proba(X[tr][ite])[:, 1]
                if valid_inner:
                    ap = float(average_precision_score(y[tr], inner_preds))
                    if ap > best_ap_g:
                        best_ap_g = ap
                        best_depth = d_val

        gb_pipe = Pipeline(
            [
                ("imp", SimpleImputer(strategy="median")),
                (
                    "clf",
                    HistGradientBoostingClassifier(
                        max_depth=best_depth,
                        min_samples_leaf=max(1, min(5, len(tr) // 4)),
                        max_iter=60,
                        random_state=random_state,
                    ),
                ),
            ]
        )
        gb_pipe.fit(X[tr], y[tr])
        oof_gbdt[te] = gb_pipe.predict_proba(X[te])[:, 1]

    if leakage_violations > 0:
        raise AssertionError(f"CRITICAL DATA LEAKAGE DETECTED: {leakage_violations} fold(s) shared chemsys groups!")

    lin_roc = float(roc_auc_score(y, oof_lin))
    lin_pr = float(average_precision_score(y, oof_lin))
    gb_roc = float(roc_auc_score(y, oof_gbdt))
    gb_pr = float(average_precision_score(y, oof_gbdt))

    # Fit full linear model ONLY to inspect standardized feature weights (never used to report CV metrics!)
    full_lin = Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("sc", StandardScaler()),
            ("clf", LogisticRegression(C=1.0, max_iter=1000, class_weight="balanced")),
        ]
    )
    full_lin.fit(X, y)
    coefs = full_lin.named_steps["clf"].coef_[0].tolist()
    top_features = sorted(
        [{"feature": col, "std_coef": round(float(c), 4)} for col, c in zip(feature_cols, coefs)],
        key=lambda d: abs(d["std_coef"]),
        reverse=True,
    )

    # Feature attribution: prefer native SHAP if installed, otherwise graceful sklearn permutation + linear attribution
    X_imp = full_lin.named_steps["imp"].transform(X)
    X_std = full_lin.named_steps["sc"].transform(X_imp)
    clf_lin = full_lin.named_steps["clf"]
    attribution_backend = "permutation_plus_linear_fallback"
    mean_abs_vals: list[float] = []
    signed_vals: list[float] = []
    try:
        import shap  # type: ignore

        explainer = shap.LinearExplainer(clf_lin, X_std)
        sv = np.asarray(explainer.shap_values(X_std), dtype=float)
        if sv.ndim == 3:
            sv = sv[:, :, -1]
        mean_abs_vals = [float(np.mean(np.abs(sv[:, j]))) for j in range(len(feature_cols))]
        signed_vals = [float(np.mean(sv[:, j])) for j in range(len(feature_cols))]
        attribution_backend = "shap.LinearExplainer"
    except Exception:
        from sklearn.inspection import permutation_importance

        perm = permutation_importance(
            full_lin, X, y, scoring="average_precision", n_repeats=8, random_state=42
        )
        # Exact linear marginal contribution |w_j * (x_ij - mean_j)| + permutation AP drop
        lin_contrib = X_std * np.asarray(coefs, dtype=float)[None, :]
        mean_abs_vals = [float(np.mean(np.abs(lin_contrib[:, j]))) for j in range(len(feature_cols))]
        signed_vals = [float(coefs[j]) for j in range(len(feature_cols))]
        perm_means = perm.importances_mean.tolist()
    else:
        perm_means = [0.0] * len(feature_cols)

    feature_attributions = sorted(
        [
            {
                "feature": col,
                "mean_abs_attribution": round(float(ma), 5),
                "signed_direction": round(float(sd), 5),
                "std_coef": round(float(c), 4),
                "perm_pr_auc_drop": round(float(pm), 5),
            }
            for col, ma, sd, c, pm in zip(feature_cols, mean_abs_vals, signed_vals, coefs, perm_means)
        ],
        key=lambda d: d["mean_abs_attribution"],
        reverse=True,
    )

    summary: dict[str, Any] = {
        "input_provenance": provenance,
        "group_key": group_col,
        "n_samples": n_samples,
        "n_positive": n_pos,
        "n_negative": n_neg,
        "base_positive_rate": round(n_pos / n_samples, 4),
        "n_unique_groups": len(unique_groups),
        "outer_folds": k_outer,
        "zero_group_leakage_verified": leakage_violations == 0,
        "feature_columns": feature_cols,
        "models": {
            "nested_linear_group_cv": {
                "roc_auc": round(lin_roc, 4),
                "pr_auc_ap": round(lin_pr, 4),
                "polymorph_audit": evaluate_polymorph_ranking(formulas, y, oof_lin),
            },
            "nested_gbdt_group_cv": {
                "roc_auc": round(gb_roc, 4),
                "pr_auc_ap": round(gb_pr, 4),
                "polymorph_audit": evaluate_polymorph_ranking(formulas, y, oof_gbdt),
            },
        },
        "top_linear_features": top_features[:10],
        "attribution_backend": attribution_backend,
        "feature_attributions": feature_attributions,
        "audit_qa": {
            "passed": (leakage_violations == 0) and (provenance != "") and math.isfinite(lin_pr),
            "checks": {
                "zero_chemsys_leakage": leakage_violations == 0,
                "both_roc_and_pr_auc_reported": True,
                "provenance_declared": bool(provenance.strip()),
            },
        },
    }

    preds: list[dict[str, Any]] = []
    for idx, r in enumerate(clean_rows):
        preds.append(
            {
                "material_id": r.get("material_id", f"mat_{idx:04d}"),
                "formula": formulas[idx],
                group_col: groups[idx],
                "y_true": int(y[idx]),
                "outer_fold": int(fold_ids[idx]),
                "prob_linear_gcv": round(float(oof_lin[idx]), 5),
                "prob_gbdt_gcv": round(float(oof_gbdt[idx]), 5),
            }
        )
    return summary, preds


def run_project_descriptor_audit(
    results_csv: Path,
    out_dir: Path,
    pool_csv: Path | None = None,
    feature_cols: list[str] | None = None,
    provenance: str = "strict_0K_static",
    group_col: str = "chemsys",
    label_col: str = "label",
) -> dict[str, Any]:
    """End-to-end Stage 5 runner: auto-extracts 0 K CIF descriptors if needed, then runs Nested Group-CV."""
    res_rows = list(csv.DictReader(results_csv.open(encoding="utf-8")))
    cif_map: dict[str, Path] = {}
    if pool_csv is not None and pool_csv.is_file():
        for pr in csv.DictReader(pool_csv.open(encoding="utf-8")):
            raw_cif = pr.get("cif_path", "")
            if raw_cif:
                cp = Path(raw_cif)
                if not cp.is_file() and not cp.is_absolute():
                    cp = (pool_csv.resolve().parent / cp).resolve()
                cif_map[pr["material_id"]] = cp

    enriched: list[dict[str, Any]] = []
    auto_cols: list[str] = []
    for r in res_rows:
        row = dict(r)
        mid = str(row.get("material_id", ""))
        cif_p = cif_map.get(mid)
        if cif_p is None and row.get("cif_path"):
            cp = Path(row["cif_path"])
            if not cp.is_file() and not cp.is_absolute():
                cp = (results_csv.resolve().parent / cp).resolve()
            cif_p = cp
        if feature_cols is None and cif_p is not None and cif_p.is_file():
            try:
                atoms = ase_read(str(cif_p))
                feats = extract_0k_structure_features(atoms)
                row.update(feats)
                if not row.get(group_col):
                    row[group_col] = canonical_chemsys_from_formula_or_atoms(atoms=atoms)
                if not auto_cols:
                    auto_cols = list(feats.keys())
            except Exception:
                pass
        if not row.get(group_col):
            row[group_col] = canonical_chemsys_from_formula_or_atoms(str(row.get("formula", "")))
        enriched.append(row)

    use_cols = list(feature_cols) if feature_cols else auto_cols
    if not use_cols:
        raise ValueError(
            "No numeric feature columns available. Provide --pool <csv_with_cifs> for automatic 0 K feature "
            "extraction or pass --feature-cols col1,col2,..."
        )

    summary, preds = run_leakfree_group_cv(
        enriched,
        feature_cols=use_cols,
        label_col=label_col,
        group_col=group_col,
        provenance=provenance,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "descriptor_audit_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (out_dir / "cv_predictions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(preds[0].keys()))
        w.writeheader()
        w.writerows(preds)
    attrs = summary.get("feature_attributions") or []
    if attrs:
        with (out_dir / "feature_attributions.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(attrs[0].keys()))
            w.writeheader()
            w.writerows(attrs)
    return summary
