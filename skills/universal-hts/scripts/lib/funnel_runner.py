"""Stage 2: Universal sharded, fingerprint-validated, atomic-checkpoint multi-tier HTS funnel runner."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from ase.io import read

from .evaluator_base import BaseHTSEvaluator

SLURM_MPI_DROP_PREFIXES = ("SLURM_", "PMI_", "PMIX_", "HYDRA_", "I_MPI_", "OMPI_", "MPIR_")


def make_clean_subenv(threads: int = 1) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(SLURM_MPI_DROP_PREFIXES)}
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        env[k] = str(max(1, int(threads)))
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _atomic_write_text(path: Path, text: str) -> None:
    """Write text to a sibling temporary file and atomically rename via os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def compute_run_fingerprint(
    recipe: dict[str, Any],
    evaluator: BaseHTSEvaluator,
    cif_path: Path,
    force_tier2: bool,
) -> str:
    """Bind checkpoints to recipe funnel/QA config + evaluator source/version + structure bytes + mode."""
    recipe_blob = json.dumps(
        {"funnel": recipe.get("funnel"), "qa_gates": recipe.get("qa_gates")},
        sort_keys=True,
        separators=(",", ":"),
    )
    struct_bytes = cif_path.read_bytes() if cif_path.is_file() else b""
    h = hashlib.sha256()
    h.update(recipe_blob.encode("utf-8"))
    h.update(b"|")
    h.update(evaluator.get_source_fingerprint().encode("utf-8"))
    h.update(b"|")
    h.update(struct_bytes)
    h.update(b"|")
    h.update(b"force_t2=1" if force_tier2 else b"force_t2=0")
    return h.hexdigest()[:24]


def _resolve_cif_path(raw_path: str, base_dir: Path | None) -> Path:
    p = Path(raw_path)
    if p.is_file() or p.is_absolute() or base_dir is None:
        return p
    cand = (base_dir / p).resolve()
    return cand if cand.is_file() else p


def _merge_scalar_diagnostics(rec: dict[str, Any], diag: Any) -> None:
    """Flatten JSON-serializable scalar diagnostics from evaluator into checkpoint record."""
    if not isinstance(diag, dict):
        return
    for k, v in diag.items():
        if k in rec and rec[k] is not None:
            continue
        if isinstance(v, (int, float, str, bool)) or v is None:
            rec[k] = v


def run_sharded_funnel(
    rows: list[dict[str, str]],
    evaluator: BaseHTSEvaluator,
    recipe: dict[str, Any],
    out_dir: Path,
    shard_id: int = 1,
    num_shards: int = 1,
    force_tier2: bool = False,
    scratch_root: Path | None = None,
    allow_demo: bool = False,
    base_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Run Tier-1 -> Tier-2 funnel over assigned shard with fingerprint-validated atomic checkpoints."""
    evaluator.validate_metric_contract(allow_demo=allow_demo)

    per_mat_dir = out_dir / "per_material"
    per_mat_dir.mkdir(parents=True, exist_ok=True)
    s_root = scratch_root or Path(os.environ.get("UHTS_SCRATCH_DIR", "/tmp"))
    target_key = recipe["funnel"]["target_metric"]

    assigned = [r for i, r in enumerate(rows) if (i % num_shards) == (shard_id - 1)]
    results: list[dict[str, Any]] = []

    for row in assigned:
        mid = row["material_id"]
        formula = row.get("formula") or mid
        cif_p = _resolve_cif_path(row["cif_path"], base_dir)
        fp_hash = compute_run_fingerprint(recipe, evaluator, cif_p, force_tier2=force_tier2)
        ckpt = per_mat_dir / f"{mid}_{formula}.json"

        if ckpt.is_file():
            try:
                cached = json.loads(ckpt.read_text(encoding="utf-8"))
                if cached.get("status") != "ERROR" and cached.get("run_fingerprint") == fp_hash:
                    results.append(cached)
                    continue
            except Exception:
                pass  # Corrupted checkpoint -> recompute cleanly

        t0 = time.time()
        tmp_dir = s_root / f"uhts_s{shard_id:02d}_{os.getpid()}_{mid}"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            atoms = read(str(cif_p))
            is_ref = str(row.get("is_reference", "")).strip().lower() in {"true", "1", "yes"}
            t1 = evaluator.tier1_evaluate(atoms, row, tmp_dir / "tier1")
            promoted = bool(force_tier2 or is_ref or t1.get("pass_tier1", False))
            chemsys_val = str(row.get("chemsys", "")).strip() or "-".join(sorted(set(atoms.get_chemical_symbols())))

            rec: dict[str, Any] = {
                "material_id": mid,
                "formula": formula,
                "chemsys": chemsys_val,
                "sg_symbol": row.get("sg_symbol", row.get("spacegroup", "")),
                "run_fingerprint": fp_hash,
                "evaluator": evaluator.get_source_fingerprint(),
                "status": t1.get("status", "OK"),
                "tier1_converged": bool(t1.get("converged", False)),
                "tier1_score": t1.get("tier1_score"),
                "pass_tier1": bool(t1.get("pass_tier1", False)),
                "tier2_ran": False,
                "all_converged": bool(t1.get("converged", False)),
                "target_value": None,
                target_key: None,
                "label": "filtered_tier1",
                "min_dmin_ratio": t1.get("min_dmin_ratio"),
                "max_strain_pct": t1.get("max_strain_pct"),
            }
            if is_ref:
                rec["is_reference"] = True
                if str(row.get("expected_label", "")).strip():
                    rec["expected_label"] = str(row.get("expected_label", "")).strip()
                if str(row.get("reference_value", "")).strip():
                    rec["reference_value"] = str(row.get("reference_value", "")).strip()
            _merge_scalar_diagnostics(rec, t1.get("diagnostics"))
            _merge_scalar_diagnostics(
                rec,
                {k: v for k, v in t1.items() if k not in {"status", "converged", "pass_tier1", "tier1_score", "diagnostics", "configurations"}},
            )
            if isinstance(t1.get("configurations"), dict):
                rec["configurations"] = t1["configurations"]

            if promoted and t1.get("status") == "OK":
                t2 = evaluator.tier2_evaluate(atoms, row, t1, tmp_dir / "tier2")
                rec["tier2_ran"] = True
                rec["status"] = t2.get("status", "OK")
                rec["all_converged"] = bool(t1.get("converged", False) and t2.get("converged", False))
                rec["target_value"] = t2.get("target_value")
                rec[target_key] = t2.get(target_key, t2.get("target_value"))
                rec["label"] = t2.get("label", "neutral")
                rec["min_dmin_ratio"] = t2.get("min_dmin_ratio", rec["min_dmin_ratio"])
                rec["max_strain_pct"] = t2.get("max_strain_pct", rec["max_strain_pct"])
                _merge_scalar_diagnostics(rec, t2.get("diagnostics"))
                _merge_scalar_diagnostics(
                    rec,
                    {k: v for k, v in t2.items() if k not in {"status", "converged", "target_value", target_key, "label", "diagnostics", "configurations"}},
                )
                if isinstance(t2.get("configurations"), dict):
                    rec["configurations"] = t2["configurations"]

            rec["elapsed_s"] = round(time.time() - t0, 3)
        except Exception as exc:
            rec = {
                "material_id": mid,
                "formula": formula,
                "chemsys": row.get("chemsys", ""),
                "sg_symbol": row.get("sg_symbol", ""),
                "run_fingerprint": fp_hash,
                "evaluator": evaluator.get_source_fingerprint(),
                "status": "ERROR",
                "tier1_converged": False,
                "tier2_ran": False,
                "all_converged": False,
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed_s": round(time.time() - t0, 3),
            }
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        _atomic_write_text(ckpt, json.dumps(rec, indent=2) + "\n")
        results.append(rec)

    # Record per-shard manifest atomically (zero contention across parallel Slurm shards)
    shard_dir = out_dir / "shards"
    shard_manifest = {
        "shard_id": shard_id,
        "num_shards": num_shards,
        "n_assigned": len(assigned),
        "n_ok": sum(1 for r in results if r.get("status") == "OK"),
        "n_error": sum(1 for r in results if r.get("status") == "ERROR"),
    }
    _atomic_write_text(shard_dir / f"shard_{shard_id:04d}.json", json.dumps(shard_manifest, indent=2) + "\n")
    return results


def aggregate_funnel_master(out_dir: Path, master_csv: Path) -> int:
    """Atomically aggregate all per_material/*.json checkpoints into a unified master CSV."""
    per_mat_dir = out_dir / "per_material"
    files = sorted(per_mat_dir.glob("*.json"))
    raw_rows = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    if not raw_rows:
        return 0
    rows: list[dict[str, Any]] = []
    for r in raw_rows:
        flat: dict[str, Any] = {}
        for k, v in r.items():
            if k == "configurations" and isinstance(v, dict):
                flat["n_configurations"] = v.get("n_configurations")
                flat["ground_state_configuration"] = v.get("ground_state_label")
                flat["config_energy_spread_meV"] = v.get("energy_spread_meV")
            elif isinstance(v, (dict, list)):
                continue
            else:
                flat[k] = v
        rows.append(flat)

    fieldnames: list[str] = []
    for r in rows:
        for k in r.keys():
            if k not in fieldnames:
                fieldnames.append(k)

    master_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp_csv = master_csv.parent / f".{master_csv.name}.{os.getpid()}.tmp"
    with tmp_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp_csv, master_csv)
    return len(rows)
