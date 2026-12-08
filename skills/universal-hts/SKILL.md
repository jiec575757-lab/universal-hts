---
name: universal-hts
description: >-
  Build, run, and audit high-throughput materials screening (HTS) workflows using a fixed
  7-stage meta-paradigm with strict physical-metric contracts, stoichiometry+geometry pool
  deduplication, mandatory sentinel gates, fingerprint-validated atomic checkpoints, hard QA
  gates, and a zero-dependency progress dashboard. Use when structuring a new crystal
  screening campaign or ingesting an HTS paper/codebase into a reusable recipe + evaluator
  plugin. Deep Wannier mechanism decomposition, Group-CV descriptor modeling, and PRL figure
  rendering are delegated to external specialist skills (e.g., matphys-skills).
---

# `universal-hts` — Universal High-Throughput Materials Screening Framework (`v2.8.1`)

A full-stack, domain-agnostic high-throughput screening (HTS) framework (**Stages -1 through 6 standalone**) backed by a distilled **800-paper / 12-domain HTS literature knowledge index** (`references/literature_knowledge_index.yaml`, queryable via `run_hts.py knowledge`), **automatic post-screening structured Markdown report (`qa/screening_report.md`, including a per-stage Tool & Source Provenance Registry) + 3-panel publication overview figure (`Fig_screening_overview.{png,pdf,svg}`)**, and verified across **5 distinct physical morphologies** (3D anharmonic bulk phonons, 2D catalytic surface slabs, high-temperature solid-electrolyte MD, paired nonpolar/polar ferroelectric switching paths, and 2D multi-spin-configuration magnetic monolayers).

> **Honest Scope Boundary**:
> - **Delivered standalone by this repository (Full Stages -1 to 6)**: Step 0 recipe-driven 3-tier dependency probe & safe isolated venv bootstrap (`check_env.py`), **instant 800-paper / 12-domain / 36-curated-workflow lookup (`run_hts.py knowledge`)**, Stage -1 unified public structure fetcher (`run_hts.py fetch --source optimade|mp|jarvis`), **offline 10-domain Reference Benchmark library (`references/golden_sentinels/`, 67 canonical CIFs including Smidt 2020 polar/nonpolar endpoint pairs)**, Stage 0 crystal pool cleaning & vacuum-aware stoichiometry+geometry deduplication, Stage 1 mandatory benchmark calibration (`run_hts.py benchmark`, alias `sentinel`: linear MAE, multi-order `log10_mae`, Spearman $\rho$, signed `mean_bias`, and external `reference_value` checks), Stage 2 sharded resumable funnel + **multi-configuration branch evaluation (`FM`/`AFM`/`polar`/`nonpolar`)** + atomic `merge`, **pymatgen convex-hull $E_{\text{hull}}$ engine (`run_hts.py hull`)**, Stage 3 hard QA gatekeeper (**`G0–G10`** including `G9_POLAR_BRANCH_CONTINUITY` & `G10_THERMODYNAMIC_STABILITY`), **Stage 5 leak-free 0 K descriptors + Nested `StratifiedGroupKFold(chemsys)` (`ROC-AUC` & `PR-AUC`) + SHAP/permutation feature attribution (`run_hts.py descriptors`)**, **Stage 6 automatic structured screening report (`qa/screening_report.md`: background, objectives, pool composition, standardized workflow, multi-dimensional results & cohort enrichment, limitations & verification, and per-stage tool & source provenance registry) + 3-panel overview figure (`Fig_screening_overview`: tapering funnel + cohort classification bars + 2D mechanism map with auto 3D crystal structure insets in 600 dpi PNG + Type-42 PDF + editable SVG)**, **5 verified end-to-end distilled literature cases**, Slurm script generation, reviewer `qa/audit_log.md`, and live/offline HTML dashboard.
> - **Optional deep specialist extensions**: Deep Wannier90/LOBSTER microscopic tight-binding 4-term closure and finite-T VASP deep-core workflows remain available in companion specialist skills ([`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills)). For new custom domains, scaffolded `evaluator.py` skeletons safely raise `NotImplementedError` until wired.

---

## Two Operating Modes

| Mode | When to Use | What the Agent Does |
| :--- | :--- | :--- |
| **Mode A: Run a Domain Recipe** | User specifies a target material property & crystal pool | Query `run_hts.py knowledge` for literature paradigms, pick/adapt one of **10 domain recipes** (`references/recipes/INDEX.md`) or **5 verified cases** (`references/literature_cases/INDEX.md`), run Step 0 3-tier dependency probe, fetch CIFs via `run_hts.py fetch`, scaffold with `ingest_recipe.py`, wire domain calculator, run Stages 0–6 |
| **Mode B: Ingest Paper / Project → Recipe** | User drops an HTS paper or existing lab codebase | Read [references/ingest-paper-to-recipe.md](./references/ingest-paper-to-recipe.md), extract the 7-stage contract + `dependencies` block into `recipe.yaml` + `BaseHTSEvaluator` declaring `SUPPORTED_METRICS` + Reference Benchmark CIFs + `pytest` tests |

---

## Mandatory Engineering Safety Contracts (`v2.8.1`)

1. **Recipe-Driven 3-Tier Safe Dependency Bootstrap (Never Break the User's Machine)**: Every recipe declares `dependencies` across 3 safety tiers. Before Stage 0, ALWAYS run `check_env.py --recipe <yaml>`:
   - **Tier 1 (Lightweight Open-Source Python)**: Auto-installable into an isolated `<project_slug>/.venv` via `--install-python --venv <project_slug>/.venv` (never pollute global Python silently).
   - **Tier 2 (Heavy MLIPs / Multi-Hundred-MB Weights, e.g., `mattersim`, `mace-torch`, `uni-hamgnn`)**: List commands & download sizes first; **NEVER download silently** (`--install-tier2` aborts unless `--confirm-heavy` is explicitly passed after user approval).
   - **Tier 3 (Licensed / HPC Binaries, e.g., `vasp_std`, `POTCAR`, `pw.x`)**: NEVER attempt to download; probe `PATH`/env vars, generate an env config template via `--write-env-template <slug>/hpc_env.sh`, or switch to HPC Slurm script mode (`run_hts.py submit`).
2. **Strict Physical-Metric Contract (`MetricContractError`)**: Every evaluator MUST declare `SUPPORTED_METRICS` (exact observable names it physically computes). Passing a static `vasp_hpc` (`band_gap_eV`/`total_energy_eV`) plugin to a ferroelectric (`spontaneous_polarization_uC_cm2`) recipe **immediately aborts** rather than mislabeling a band gap as polarization. Demo stubs (`IS_DEMO_ONLY=True`) are blocked unless `--allow-demo` is explicitly passed.
3. **Non-Vacuous, Multi-Order & Bias-Audited Benchmark Calibration Gate**: `sentinel_bench.py` requires $\ge 1$ labeled positive AND $\ge 1$ labeled negative benchmark control. Reports linear MAE, signed `mean_bias` (catches gas-phase/functional reference shifts like PBE vs RPBE!), multi-order `log10_mae` / Spearman $\rho$, and external `reference_value` validation. `run_hts.py funnel` checks `sentinel/sentinel_scoreboard.json` before starting unless `--skip-sentinel-gate` is explicitly passed.
4. **Vacuum-Aware 2D/Slab & Bulk Stoichiometry + Geometry Deduplication**: Stage 0 deduplicates on `(exact_stoichiometry, spacegroup, nprim)` **plus** rotation/translation-invariant lattice & periodic pair-distance signatures — preserving `Si2O3` vs `Si3O2` and same-spacegroup polymorphs, while automatically detecting vacuum axes ($\ge 6\text{ \AA}$) so identical 2D/slab structures with different vacuum thicknesses (e.g., 15 Å vs 22 Å) deduplicate cleanly without destructive 3D cell collapse.
5. **Fingerprint-Validated Atomic Checkpoints, Multi-Configuration Branches & Lock-Free Sharding**: Every `per_material/*.json` binds a SHA-256 `run_fingerprint` of `(recipe funnel/QA, evaluator class/version/source, CIF bytes, force_tier2)`, writes via `os.replace()`, and supports standardized multi-configuration branch summaries (`BaseHTSEvaluator.build_configuration_summary` for `FM`/`AFM`/`polar`/`nonpolar` states). Multi-shard (`--num-shards > 1`) runs never concurrently overwrite `funnel_master.csv`; run `run_hts.py merge` once all shards complete.
6. **Missing-Field-Strict & Morphology-Aware QA (`G0–G10`)**: Missing/NaN `min_dmin_ratio` or `max_strain_pct` ALWAYS fails `G3/G4`. Optional recipe gates activate `G6_DYNAMIC_STABILITY` (`min_phonon_freq_THz`), `G7_ADSORBATE_INTEGRITY` (`require_no_desorption`, `max_surface_rms_A`), `G8_HOST_FRAMEWORK_STABILITY` (`max_host_rmsd_A` — prevents melted MD liquids from masquerading as superionic conductors!), `G9_POLAR_BRANCH_CONTINUITY` (intercepts metallic switching paths `path_min_gap_eV < 0.01 eV` and branch quantum jumps), and `G10_THERMODYNAMIC_STABILITY` (`max_e_hull_meV_atom`). Gray-zone warnings measure distance to `funnel.positive_threshold`.

---

## Step-by-Step Workflow

### Step 0: Recipe-Driven Dependency Probe → 3-Tier Safe Bootstrap
First list available recipes, then probe the selected recipe's 3-tier dependencies **before entering Stage 0**:
```bash
python3 <skill>/scripts/list_recipes.py

# 1) Probe exact Ready / Tier-1 / Tier-2 / Tier-3 status for the chosen recipe:
python3 <skill>/scripts/check_env.py --recipe <skill>/references/recipes/<recipe_name>.yaml

# 2) Auto-install missing Tier-1 lightweight Python packages into an isolated venv:
python3 <skill>/scripts/check_env.py \
  --recipe <skill>/references/recipes/<recipe_name>.yaml \
  --install-python --venv <project_slug>/.venv

# 3) ONLY AFTER user approves download size for Tier-2 heavy MLIPs/weights:
python3 <skill>/scripts/check_env.py \
  --recipe <skill>/references/recipes/<recipe_name>.yaml \
  --install-tier2 --confirm-heavy --venv <project_slug>/.venv

# 4) If Tier-3 DFT/HPC tools (e.g. VASP/POTCAR) are missing locally, emit env template:
python3 <skill>/scripts/check_env.py \
  --recipe <skill>/references/recipes/<recipe_name>.yaml \
  --write-env-template <project_slug>/hpc_env.sh
```
*(You can also run `sh <skill>/scripts/setup.sh` for a baseline check + `pytest`, or forward any `check_env.py` flags directly to `setup.sh`.)*

### Step 1: Confirm Scope & Scaffold Campaign (🛑 Wait for User)
Confirm recipe/mode, resolved Tier-1/2/3 tooling, CIF pool, real domain calculator implementation, and compute budget. Then scaffold:
```bash
python3 <skill>/scripts/ingest_recipe.py \
  --recipe <skill>/references/recipes/<recipe_name>.yaml \
  --out-dir <project_slug>
```
This creates `<project_slug>/` with `recipe.yaml`, `study_brief.md`, `sentinel/sentinel_pool.csv` (pre-filled from offline Reference Benchmarks; populate real CIF paths), `evaluator.py` (raises `NotImplementedError` until wired), and `test_evaluator.py`.

### Step 2: Stage 0 (Pool Hygiene) & Stage 1 (Reference Benchmark Calibration — 🛑 Wait)
```bash
python3 <skill>/scripts/run_hts.py pool \
  --recipe <project_slug>/recipe.yaml \
  --input-dir <raw_cifs> \
  --out <project_slug>/pool/clean_pool.csv \
  --dropped-out <project_slug>/pool/dropped.csv

python3 <skill>/scripts/run_hts.py benchmark \
  --recipe <project_slug>/recipe.yaml \
  --benchmark-csv <project_slug>/sentinel/sentinel_pool.csv \
  --evaluator <project_slug>/evaluator.py \
  --out-dir <project_slug>/sentinel
```
Review `sentinel/sentinel_scoreboard.json` and **wait for user sign-off**.

### Step 3: Stage 2 (Multi-Tier Funnel) & Atomic Merge
Single-node / local run:
```bash
python3 <skill>/scripts/run_hts.py funnel \
  --recipe <project_slug>/recipe.yaml \
  --pool <project_slug>/pool/clean_pool.csv \
  --evaluator <project_slug>/evaluator.py \
  --out-dir <project_slug>/funnel
```
Multi-shard Slurm HPC run:
```bash
python3 <skill>/scripts/run_hts.py submit --project <project_slug> --evaluator <project_slug>/evaluator.py --num-shards 16
# After all Slurm shards complete, merge atomically:
python3 <skill>/scripts/run_hts.py merge --out-dir <project_slug>/funnel
```

### Step 4: Stage 3 (Hard Technical QA Gate)
```bash
python3 <skill>/scripts/run_hts.py qa \
  --recipe <project_slug>/recipe.yaml \
  --results-csv <project_slug>/funnel/funnel_master.csv \
  --out-dir <project_slug>/qa
```
**Must exit `0`**.

### Step 5: Stages 4–6 (Descriptors, PRL 3-Panel Overview Figure, Structured Screening Report & Dashboard)
```bash
# Stage 5: Leak-free 0 K descriptors + Nested chemsys StratifiedGroupKFold (ROC-AUC & PR-AUC)
python3 <skill>/scripts/run_hts.py descriptors --project <project_slug>

# Stage 6a: APS/PRL summary + 3-panel screening overview figure (funnel + classification + 2D map & 3D crystal insets)
python3 <skill>/scripts/run_hts.py plot --project <project_slug>

# Stage 6b: Automatic structured screening report (qa/screening_report.md) + overview figure + audit_log.md + offline dashboard
python3 <skill>/scripts/run_hts.py report --project <project_slug> --export-dashboard
python3 <skill>/scripts/run_hts.py dashboard --project <project_slug> --port 8765
```
**Mandatory Post-Screening Deliverables** (auto-generated on single-shard `funnel` completion and refreshed with full QA/descriptor context on `report`):
- `<project_slug>/qa/screening_report.md`: Complete structured screening report covering **Background** (with 800-paper KB citation match), **Objectives**, **Pool Composition**, **Standardized Workflow (Mermaid + gate table)**, **Multi-Dimensional Results & Cohort Enrichment**, **Top-15 Candidates**, **Limitations & Domain-Tailored Verification Checklist**, **Per-Stage Tooling & Source Provenance Registry** (exact tools invoked, runtime versions, and authoritative origins at every stage), and **Archived Deliverables**.
- `<project_slug>/figures/{PNG_600dpi,PDF_vector,SVG_vector}/Fig_screening_overview.{png,pdf,svg}`: 3-panel publication overview figure (Panel a: 5-stage tapering funnel; Panel b: Positive vs Inactive cohort classification bars; Panel c: 2D mechanism scatter map with auto-placed 3D crystal insets).

*(Deep Wannier90/LOBSTER microscopic tight-binding 4-term closure remains available via companion specialist skills in `matphys-skills`.)*

---

## Built-In Evaluator Plugins & Supported Metrics

| Plugin Name (`--evaluator`) | Supported Physical Metrics (`SUPPORTED_METRICS`) | Intended Use |
| :--- | :--- | :--- |
| `ase_mlip` | `energy_per_atom_eV` | Generic ASE/MLIP structural relaxation (`EMT`, `LJ`, `MatterSim`, `MACE`) |
| `vasp_hpc` | `band_gap_eV`, `total_energy_eV` | Static VASP 6.x SCF (`ICORELEVEL=1`, `LORBIT=11`, auto `ALGO=All` retry) |
| `qe_hpc` | `band_gap_eV`, `total_energy_eV` | Static Quantum ESPRESSO `pw.x` SCF (`disk_io='none'`) |
| `builtin_demo` | `demo_volume_metric` (`IS_DEMO_ONLY=True`) | Pipeline dry-run & CI testing ONLY (requires `--allow-demo`) |
| `<project>/evaluator.py` | Recipe's exact `target_metric` | Domain-specific calculator implemented for any of the 10 recipes or new papers |

---

## CLI Quick Reference (`S=<skill>/scripts`)

| Task | Command |
| :--- | :--- |
| Setup & self-tests | `sh $S/setup.sh` · `python3 $S/check_env.py` · `pytest $S/tests -v` |
| Step 0: Recipe 3-tier env probe | `python3 $S/check_env.py --recipe <yaml> [--json \| --install-python --venv <dir> \| --write-env-template <sh>]` |
| Literature KB lookup (800 papers) | `python3 $S/run_hts.py knowledge [--domain D01..D12 \| --query <kw> \| --tool <name>]` |
| Stage -1: Fetch public CIFs | `python3 $S/run_hts.py fetch --source optimade\|mp\|jarvis [--provider mp\|oqmd\|cod] --elements Si,O --out-dir <dir>` |
| List & validate recipes | `python3 $S/list_recipes.py` |
| Scaffold campaign + Reference Benchmarks | `python3 $S/ingest_recipe.py --recipe <yaml> --out-dir <slug>` |
| Stage 0: Clean & dedup CIF pool | `python3 $S/run_hts.py pool --recipe <yaml> --input-dir <dir> --out <csv>` |
| Stage 1: Benchmark calibration | `python3 $S/run_hts.py benchmark --recipe <yaml> --benchmark-csv <csv> --evaluator <plugin\|py> --out-dir <dir>` |
| Stage 2: Sharded funnel | `python3 $S/run_hts.py funnel --recipe <yaml> --pool <csv> --evaluator <plugin\|py> --out-dir <dir> [--no-auto-report]` |
| Stage 2b: Atomic multi-shard merge | `python3 $S/run_hts.py merge --out-dir <slug>/funnel` |
| Stage 2c: Convex-hull $E_{\text{hull}}$ | `python3 $S/run_hts.py hull --candidates <csv> [--references <json\|csv>] --out <csv>` |
| Stage 2 (HPC): Slurm array script | `python3 $S/run_hts.py submit --project <slug> --evaluator <plugin\|py> --num-shards 16` |
| Stage 3: Hard QA gatekeeper (`G0–G10`) | `python3 $S/run_hts.py qa --recipe <yaml> --results-csv <csv> --out-dir <dir>` |
| Stage 5: Leak-free Group-CV + SHAP | `python3 $S/run_hts.py descriptors --project <slug> [--provenance strict_0K_static]` |
| Stage 6: PRL summary + 3-panel overview | `python3 $S/run_hts.py plot --project <slug> [--stem Fig1_hts_summary] [--overview-stem Fig_screening_overview]` |
| Stages 4–6: Full report, overview & HTML | `python3 $S/run_hts.py report --project <slug> --export-dashboard [--lang zh\|en]` |
| Live Web / Offline dashboard | `python3 $S/run_hts.py dashboard --project <slug> [--port 8765 \| --export-html <file>]` |

## Reference Manuals (Read On Demand)

| Reference File | When to Read |
| :--- | :--- |
| [references/literature_knowledge_index.yaml](./references/literature_knowledge_index.yaml) | Step 0/1: Distilled 51 KB index of 800 top-tier HTS papers (12 domains, 36 curated workflows, 62 reference benchmarks) |
| [references/recipes/INDEX.md](./references/recipes/INDEX.md) | Step 1: Browse all 10 built-in domain recipes + `_template.yaml` |
| [references/golden_sentinels/INDEX.md](./references/golden_sentinels/INDEX.md) | Step 1 / Stage 1: Offline 10-domain Reference Benchmark CIF library (67 crystals incl. Smidt 2020 pairs) |
| [references/literature_cases/INDEX.md](./references/literature_cases/INDEX.md) | Step 1 / Benchmarking: 5 verified cross-morphology distilled literature cases |
| [references/universal-paradigm.md](./references/universal-paradigm.md) | Step 1 & 5: 7-stage methodology and cross-domain reviewer defense checklist |
| [references/ingest-paper-to-recipe.md](./references/ingest-paper-to-recipe.md) | Mode B: Convert any published HTS paper or codebase into a reusable recipe + plugin |
| [references/hpc-engine-contract.md](./references/hpc-engine-contract.md) | Step 1–3: `BaseHTSEvaluator` contract, `SUPPORTED_METRICS`, multi-config branches, Slurm sharding |
| [references/dashboard-and-audit.md](./references/dashboard-and-audit.md) | Step 5: Live Web dashboard, offline HTML export, and automated scientific audit |
