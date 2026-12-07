# HPC Engine & `BaseHTSEvaluator` Plugin Contract

## 1. Implementing a Domain Evaluator

Every domain plugin subclasses `lib.evaluator_base.BaseHTSEvaluator` and implements two pure methods:

```python
class MyDomainEvaluator(BaseHTSEvaluator):
    def tier1_evaluate(self, atoms, meta, scratch_dir) -> dict:
        # Fast proxy / MLIP / symmetry evaluation
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": 1.25,          # primary screening quantity
            "pass_tier1": True,           # whether to promote to Tier-2
            "min_dmin_ratio": 0.92,
            "max_strain_pct": 1.4,
        }

    def tier2_evaluate(self, atoms, meta, tier1_out, scratch_dir) -> dict:
        # High-fidelity DFT / MD verification
        return {
            "status": "OK",
            "converged": True,
            "target_value": 1.18,         # final DFT metric
            "label": "positive",          # positive | negative | neutral
            "min_dmin_ratio": 0.92,
            "max_strain_pct": 1.4,
        }
```

## 2. Guarantees Provided Automatically by `funnel_runner.py`

Plugin authors NEVER need to re-implement:
- **Slurm array sharding** (`--shard-id` / `--num-shards` deterministic modulo partitioning);
- **Per-material JSON checkpointing** (`per_material/<material_id>_<formula>.json`, skips non-ERROR completed items on walltime resume);
- **Isolated node-local scratch** (`/tmp/uhts_s<shard>_<pid>_<id>`) automatically wiped in `finally:`;
- **PMI/MPI environment stripping** (`SLURM_*`, `PMI_*`, `I_MPI_*`, `OMPI_*`) for single-rank helper binaries;
- **Master CSV aggregation** (`funnel_master.csv`) feeding directly into `run_hts.py qa`.
