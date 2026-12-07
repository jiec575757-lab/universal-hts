"""Stage 2: Universal sharded, resumable multi-tier HTS funnel runner with /tmp scratch isolation."""
from __future__ import annotations

import csv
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


def run_sharded_funnel(
    rows: list[dict[str, str]],
    evaluator: BaseHTSEvaluator,
    recipe: dict[str, Any],
    out_dir: Path,
    shard_id: int = 1,
    num_shards: int = 1,
    force_tier2: bool = False,
    scratch_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Run Tier-1 -> Tier-2 funnel over assigned shard with JSON checkpointing and /tmp cleanup."""
    per_mat_dir = out_dir / "per_material"
    per_mat_dir.mkdir(parents=True, exist_ok=True)
    s_root = scratch_root or Path(os.environ.get("UHTS_SCRATCH_DIR", "/tmp"))
    target_key = recipe["funnel"]["target_metric"]

    assigned = [r for i, r in enumerate(rows) if (i % num_shards) == (shard_id - 1)]
    results: list[dict[str, Any]] = []

    for row in assigned:
        mid = row["material_id"]
        formula = row.get("formula") or mid
        ckpt = per_mat_dir / f"{mid}_{formula}.json"
        if ckpt.is_file():
            cached = json.loads(ckpt.read_text(encoding="utf-8"))
            if cached.get("status") != "ERROR":
                results.append(cached)
                continue

        t0 = time.time()
        tmp_dir = s_root / f"uhts_s{shard_id:02d}_{os.getpid()}_{mid}"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            atoms = read(str(row["cif_path"]))
            t1 = evaluator.tier1_evaluate(atoms, row, tmp_dir / "tier1")
            promoted = bool(force_tier2 or t1.get("pass_tier1", False))

            rec: dict[str, Any] = {
                "material_id": mid,
                "formula": formula,
                "chemsys": row.get("chemsys", ""),
                "sg_symbol": row.get("sg_symbol", ""),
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

            rec["elapsed_s"] = round(time.time() - t0, 3)
        except Exception as exc:
            rec = {
                "material_id": mid,
                "formula": formula,
                "chemsys": row.get("chemsys", ""),
                "sg_symbol": row.get("sg_symbol", ""),
                "status": "ERROR",
                "all_converged": False,
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed_s": round(time.time() - t0, 3),
            }
        finally:
            # Strict disk hygiene: always wipe node-local scratch immediately
            shutil.rmtree(tmp_dir, ignore_errors=True)

        ckpt.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        results.append(rec)

    return results


def aggregate_funnel_master(out_dir: Path, master_csv: Path) -> int:
    """Aggregate all per_material/*.json checkpoints into a unified master CSV."""
    per_mat_dir = out_dir / "per_material"
    files = sorted(per_mat_dir.glob("*.json"))
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    if not rows:
        return 0
    # Stable union of keys
    fieldnames: list[str] = []
    for r in rows:
        for k in r.keys():
            if k not in fieldnames:
                fieldnames.append(k)
    master_csv.parent.mkdir(parents=True, exist_ok=True)
    with master_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)
