"""Universal Slurm array script generator, checkpoint progress tracker, and PMI-safe subenv."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SLURM_MPI_DROP_PREFIXES = ("SLURM_", "PMI_", "PMIX_", "HYDRA_", "I_MPI_", "OMPI_", "MPIR_")


def make_clean_subenv(threads: int = 1, extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Strip Slurm/PMI/MPI bootstrap env vars so single-rank helper binaries never deadlock."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(SLURM_MPI_DROP_PREFIXES)}
    t = str(max(1, int(threads)))
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "TORCH_NUM_THREADS"):
        env[k] = t
    env["PYTHONUNBUFFERED"] = "1"
    if extra_env:
        env.update(extra_env)
    return env


def render_slurm_array_script(
    project_dir: str | Path,
    skill_scripts_dir: str | Path,
    evaluator_spec: str,
    job_name: str = "uhts_funnel",
    partition: str = "normal",
    num_shards: int = 16,
    cores_per_node: int = 36,
    walltime: str = "24:00:00",
    setup_cmd: str = "# source ~/miniconda3/etc/profile.d/conda.sh && conda activate matphys",
    force_tier2: bool = False,
) -> str:
    """Render a production Slurm array script with node-local /tmp scratch isolation and trap cleanup."""
    pdir = Path(project_dir).resolve()
    sdir = Path(skill_scripts_dir).resolve()
    extra_flag = " --force-tier2" if force_tier2 else ""
    return f"""#!/usr/bin/env bash
#SBATCH --job-name={job_name}
#SBATCH --partition={partition}
#SBATCH --nodes=1
#SBATCH --ntasks-per-node={cores_per_node}
#SBATCH --array=1-{num_shards}
#SBATCH --time={walltime}
#SBATCH --output={pdir}/logs/{job_name}_%A_%a.out
#SBATCH --error={pdir}/logs/{job_name}_%A_%a.err

set -euo pipefail

{setup_cmd}

SHARD_ID="${{SLURM_ARRAY_TASK_ID:-1}}"
NUM_SHARDS="{num_shards}"
export UHTS_SCRATCH_DIR="/tmp/uhts_${{SLURM_JOB_ID:-local}}_s${{SHARD_ID}}"
mkdir -p "${{UHTS_SCRATCH_DIR}}" "{pdir}/logs"
trap 'rm -rf "${{UHTS_SCRATCH_DIR}}"' EXIT

echo "[$(date -Is)] Node=$(hostname) Shard=${{SHARD_ID}}/${{NUM_SHARDS}} Scratch=${{UHTS_SCRATCH_DIR}}"

python3 "{sdir}/run_hts.py" funnel \\
  --recipe "{pdir}/recipe.yaml" \\
  --pool "{pdir}/pool/clean_pool.csv" \\
  --evaluator "{evaluator_spec}" \\
  --out-dir "{pdir}/funnel" \\
  --shard-id "${{SHARD_ID}}" \\
  --num-shards "${{NUM_SHARDS}}"{extra_flag}

echo "[$(date -Is)] Shard ${{SHARD_ID}}/${{NUM_SHARDS}} completed."
"""


def summarize_checkpoint_progress(pool_size: int, funnel_dir: Path) -> dict[str, Any]:
    """Inspect per_material/*.json checkpoints to compute live resumable campaign progress."""
    per_mat = funnel_dir / "per_material"
    if not per_mat.is_dir():
        return {
            "pool_size": pool_size,
            "completed": 0,
            "ok": 0,
            "error": 0,
            "unstable": 0,
            "tier2_ran": 0,
            "positive": 0,
            "negative": 0,
            "pct_complete": 0.0,
        }

    ok = err = unstable = t2_ran = pos = neg = 0
    files = sorted(per_mat.glob("*.json"))
    for fp in files:
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            err += 1
            continue
        st = str(d.get("status", "")).upper()
        if st == "OK":
            ok += 1
        elif st == "ERROR":
            err += 1
        else:
            unstable += 1
        if d.get("tier2_ran"):
            t2_ran += 1
        lbl = str(d.get("label", "")).lower()
        if lbl == "positive":
            pos += 1
        elif lbl == "negative":
            neg += 1

    done = len(files)
    pct = (100.0 * done / pool_size) if pool_size > 0 else 0.0
    return {
        "pool_size": pool_size,
        "completed": done,
        "ok": ok,
        "error": err,
        "unstable": unstable,
        "tier2_ran": t2_ran,
        "positive": pos,
        "negative": neg,
        "pct_complete": round(pct, 2),
    }
