---
name: universal-hts
description: >-
  Run or synthesize a complete, publication-grade high-throughput materials screening (HTS)
  campaign using a fixed 7-stage scientific meta-paradigm and pluggable domain recipes. Use
  when the user wants to launch a new HTS screening campaign for any crystal property
  (finite-T band gap, thermoelectrics, solid electrolytes, ferroelectrics, 2D magnetism,
  catalysis, etc.) without designing the workflow from scratch, or wants to ingest an
  existing HTS paper/codebase into a reusable recipe and evaluator plugin. Connects seamlessly
  with ftbg-hts, tb-mechanism-decomp, phys-descriptor-audit, and prl-figure-studio.
---

# `universal-hts` — Universal 7-Stage High-Throughput Materials Screening Engine

Stop redesigning high-throughput computational workflows from scratch for every new materials property.

Across computational materials physics, **~85–90% of a rigorous high-throughput campaign is invariant** (crystal pool hygiene, sentinel calibration, multi-tier HPC sharding & disk hygiene, hard QA gates, polymorph/control mechanism dissection, leak-free `chemsys` Group-CV descriptors, and PRL figure packaging). Only **~10–15% varies by domain**: the property evaluator (`Tier-1` proxy / `Tier-2` first-principles) and physical acceptance thresholds, encapsulated in a declarative **`recipe.yaml`**.

---

## Two Operating Modes

| Mode | When to Use | What the Agent Does |
| :--- | :--- | :--- |
| **Mode A: Run a Domain Recipe** | User specifies a target material property & crystal pool | Pick a built-in recipe from `references/recipes/INDEX.md` (or customize one), run `ingest_recipe.py` to scaffold the campaign, execute the fixed 7-stage state machine |
| **Mode B: Ingest Paper / Project → Recipe** | User drops an HTS paper or existing lab codebase and says *"turn this into a reusable HTS workflow"* | Read [references/ingest-paper-to-recipe.md](./references/ingest-paper-to-recipe.md), extract the 7-stage contract into a new `recipe.yaml` + `BaseHTSEvaluator` plugin + `pytest` regression test |

---

## The Fixed 7-Stage Universal HTS Paradigm

```text
Stage 0  Pool Hygiene ──────── CIF/POSCAR → spglib primitive reduction → element/size/dedup filter → clean_pool.csv
Stage 1  Sentinel Calibration ─ 10–30 known +/- benchmarks → Recall/Specificity/MAE/cost → 🛑 Wait for User
Stage 2  Multi-Tier Funnel ──── Tier-1 fast proxy → Tier-2 DFT confirmation (sharded, resumable, /tmp isolated)
Stage 3  Hard Technical QA ──── universal_qa.py (convergence, finite values, collisions, phase, recipe gates; FAIL = exit 1)
Stage 4  Mechanism & Controls ─ Positive/negative + same-composition polymorph dissection → delegate to tb-mechanism-decomp
Stage 5  Leak-Free Descriptors ─ Strict ground-state features + Nested chemsys Group-CV → delegate to phys-descriptor-audit
Stage 6  Audit & Delivery ───── Gray-zone & approximation sensitivity (ISPIN/SOC/functional) → delegate to prl-figure-studio
```

---

## Universal Anti-Patterns (Enforced Across ALL Domains)

1. **No raw-to-production blind launches**: Never submit >50 materials to HPC without passing **Stage 1 Sentinel Calibration** (🛑 Checkpoint 1).
2. **No single-image primitive coordination**: Always compute neighbor counts via full periodic-image `neighbor_list`, never `get_all_distances(mic=True)`.
3. **No artificial cuts that erase physical extrema**: Filter only on physical failure (non-convergence, melting, collapse, atomic clash), never arbitrary narrow empirical windows that clip valid soft/extreme candidates.
4. **No silent soft-gate admission**: Unconverged DFT runs, NaN metrics, or broken structural fidelity MUST trigger exit code `1` in `run_hts.py qa`.
5. **No Slurm PMI deadlocks or shared-disk scratch races**: Always run single-rank helper binaries with PMI/MPI env stripped and node-local `/tmp/<job>_s<shard>_<pid>` scratch cleaned in `finally:`.
6. **No overclaiming proxy accuracy**: Always publish sentinel `MAE`, `Max Error`, and `Recall/Specificity` for Tier-1 proxies and state clearly which final entries were DFT-confirmed.
7. **No chemical-system data leakage**: Any ML/descriptor validation in Stage 5 MUST group folds by canonical `chemsys` and report **both `ROC-AUC` and `PR-AUC (AP)`**.

---

## Step-by-Step Execution

### Step 0: Check Environment & Available Recipes
```bash
sh <skill>/scripts/setup.sh
python3 <skill>/scripts/list_recipes.py
```

### Step 1: Confirm Scope & Choose Mode (🛑 Wait for User)
Confirm:
- Mode A (select recipe from `references/recipes/INDEX.md`) or Mode B (ingest paper/codebase into a new recipe);
- Input crystal pool path & exclusion filters (alloys, radioactive elements, max primitive atoms);
- Tier-1 proxy engine & Tier-2 DFT engine (`VASP`, `QE`, etc.) plus compute budget;
- Required approximation audits (`ISPIN=2`, `SOC`, vdW, Hubbard `+U`).

Summarize the plan and **wait for user confirmation**.

### Step 2: Scaffold Campaign & Evaluator Plugin
```bash
python3 <skill>/scripts/ingest_recipe.py \
  --recipe <skill>/references/recipes/<recipe_name>.yaml \
  --out-dir <project_slug>
```
This creates `<project_slug>/` with `recipe.yaml`, `study_brief.md`, a ready-to-wire `evaluator.py` subclassing `BaseHTSEvaluator`, and `test_evaluator.py`.

### Step 3: Stage 0 (Pool Hygiene) & Stage 1 (Sentinel Calibration — 🛑 Wait)
```bash
python3 <skill>/scripts/run_hts.py pool \
  --recipe <project_slug>/recipe.yaml \
  --input-dir <raw_cifs> \
  --out <project_slug>/pool/clean_pool.csv

python3 <skill>/scripts/run_hts.py sentinel \
  --recipe <project_slug>/recipe.yaml \
  --sentinel-csv <project_slug>/sentinel/sentinel_pool.csv \
  --evaluator <project_slug>/evaluator.py \
  --out-dir <project_slug>/sentinel
```
Inspect `sentinel_scoreboard.json` (Recall, Specificity, MAE, Max Error, projected HPC hours) and **wait for user sign-off** before launching full production.

### Step 4: Stage 2 (Multi-Tier Funnel Execution)
```bash
python3 <skill>/scripts/run_hts.py funnel \
  --recipe <project_slug>/recipe.yaml \
  --pool <project_slug>/pool/clean_pool.csv \
  --evaluator <project_slug>/evaluator.py \
  --out-dir <project_slug>/funnel \
  --shard-id 1 --num-shards 1
```
Supports seamless Slurm array sharding (`--shard-id $SLURM_ARRAY_TASK_ID --num-shards $SLURM_ARRAY_TASK_COUNT`) and per-material JSON checkpointing.

### Step 5: Stage 3 (Hard Technical QA Gate)
```bash
python3 <skill>/scripts/run_hts.py qa \
  --recipe <project_slug>/recipe.yaml \
  --results-csv <project_slug>/funnel/funnel_master.csv \
  --out-dir <project_slug>/qa
```
**Must exit `0`**. Any failure writes exact offending IDs into `qa/universal_qa_report.json` and exits `1`.

### Step 6: Stages 4–6 (Scientific Audit, Dashboard & Delivery)
Generate the automated polymorph switch report, reviewer checklist (`qa/audit_log.md`), and interactive HTML dashboard:
```bash
python3 <skill>/scripts/run_hts.py report --project <project_slug> --export-dashboard
python3 <skill>/scripts/run_hts.py dashboard --project <project_slug> --port 8765
```
For Slurm HPC execution, generate a production array script with node-local `/tmp` isolation and resumable checkpointing:
```bash
python3 <skill>/scripts/run_hts.py submit --project <project_slug> --evaluator ase_mlip --num-shards 16
```
Built-in evaluator plugins selectable via `--evaluator`:
- `builtin_demo`: zero-dependency structural dry-run & CI plugin
- `ase_mlip`: generic ASE/MLIP relaxation (`UHTS_MLIP_BACKEND=emt|lj|mattersim|mace`)
- `vasp_hpc`: VASP 6.x (`ICORELEVEL=1, LORBIT=11`, auto `ALGO=All` retry, heavy-file cleanup)
- `qe_hpc`: Quantum ESPRESSO `pw.x` (`disk_io='none'`, auto `tmp_out` cleanup)
- Or any custom `<project_slug>/evaluator.py` subclassing `BaseHTSEvaluator`.

Hand off deep mechanism / descriptor / publication plotting to specialist companion skills (`tb-mechanism-decomp`, `phys-descriptor-audit`, `prl-figure-studio`) as needed.

---

## CLI Quick Reference (`S=<skill>/scripts`)

| Task | Command |
| :--- | :--- |
| Setup & self-tests | `sh $S/setup.sh` · `python3 $S/check_env.py` · `pytest $S/tests -v` |
| List & validate built-in recipes | `python3 $S/list_recipes.py` |
| Scaffold project from recipe | `python3 $S/ingest_recipe.py --recipe <yaml> --out-dir <slug>` |
| Stage 0: Clean & deduplicate CIF pool | `python3 $S/run_hts.py pool --recipe <yaml> --input-dir <dir> --out <csv>` |
| Stage 1: Sentinel benchmark & cost | `python3 $S/run_hts.py sentinel --recipe <yaml> --sentinel-csv <csv> --evaluator <plugin\|py> --out-dir <dir>` |
| Stage 2: Sharded multi-tier funnel | `python3 $S/run_hts.py funnel --recipe <yaml> --pool <csv> --evaluator <plugin\|py> --out-dir <dir>` |
| Stage 2 (HPC): Generate Slurm array | `python3 $S/run_hts.py submit --project <slug> --evaluator <plugin\|py> --num-shards 16` |
| Stage 3: Universal hard QA gate | `python3 $S/run_hts.py qa --recipe <yaml> --results-csv <csv> --out-dir <dir>` |
| Stage 4–6: Polymorph & audit report | `python3 $S/run_hts.py report --project <slug> --export-dashboard` |
| Live Web / Offline HTML dashboard | `python3 $S/run_hts.py dashboard --project <slug> [--port 8765 \| --export-html <file>]` |

## Reference Manuals (Read On Demand)

| Reference File | When to Read |
| :--- | :--- |
| [references/recipes/INDEX.md](./references/recipes/INDEX.md) | Step 1: Browse all 6 built-in domain recipes + `_template.yaml` |
| [references/universal-paradigm.md](./references/universal-paradigm.md) | Step 1 & 6: Detailed 7-stage methodology and cross-domain reviewer defense checklist |
| [references/ingest-paper-to-recipe.md](./references/ingest-paper-to-recipe.md) | Mode B: Standard SOP to convert any published HTS paper or existing script directory into a reusable recipe |
| [references/hpc-engine-contract.md](./references/hpc-engine-contract.md) | Step 2 & 4: `BaseHTSEvaluator` contract, Slurm sharding, PMI stripping, and scratch isolation |
| [references/dashboard-and-audit.md](./references/dashboard-and-audit.md) | Step 6: Live local Web dashboard, offline HPC HTML export, and automated scientific audit |
