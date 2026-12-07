<div align="center">

# Universal HTS

**A production-grade [Agent Skill](https://agentskills.io) that turns computational high-throughput materials screening into one fixed 7-stage paradigm with pluggable domain recipes and evaluators.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](./LICENSE)
[![Spec: SKILL.md](https://img.shields.io/badge/spec-SKILL.md-black?style=flat-square)](https://agentskills.io)
[![Recipes: 6](https://img.shields.io/badge/domain%20recipes-6-orange.svg?style=flat-square)](#built-in-domain-recipes)

[English](./README.md) · [简体中文](./README.zh-CN.md)

</div>

---

## One-Sentence Quick Start

Send this repository link to **Antigravity, Claude Code, Cursor, Codex CLI, or Gemini CLI**, and say:

> **"Install the `universal-hts` skill from `https://github.com/jiec575757-lab/universal-hts`, then run a high-throughput screening workflow for my CIF structures (or ingest this HTS paper into a reusable recipe)."**

Or install directly:

```bash
# Option A: multi-agent skills CLI
npx skills add jiec575757-lab/universal-hts --skill universal-hts

# Option B: Antigravity global discovery (~/.gemini/config/skills/)
mkdir -p ~/.gemini/config/skills
ln -s /path/to/universal-hts/skills/universal-hts ~/.gemini/config/skills/universal-hts

# Option C: Project-local (.agents/skills/)
mkdir -p .agents/skills
cp -r /path/to/universal-hts/skills/universal-hts .agents/skills/
```

---

## Why `universal-hts`?

Across computational materials science, **~85–90% of a rigorous high-throughput screening (HTS) study is invariant** — crystal pool hygiene, sentinel calibration, sharded HPC execution & disk hygiene, hard technical QA gates, mechanism dissection, leak-free `chemsys` Group-CV descriptors, and publication figure packaging.

Instead of redesigning workflows from scratch for every new property, `universal-hts` separates:
- **The Invariant 7-Stage Engine** (`SKILL.md` + `scripts/lib/` + `run_hts.py` + `pytest`), from
- **The Variable 10–15% Domain Physics** (`recipe.yaml` + a lightweight `BaseHTSEvaluator` plugin).

```text
Stage 0  Pool Hygiene ──────── CIF/POSCAR → spglib primitive reduction → element/size/dedup → clean_pool.csv
Stage 1  Sentinel Calibration ─ 10–30 known +/- benchmarks → Recall/Specificity/MAE/cost → 🛑 User Sign-Off
Stage 2  Multi-Tier Funnel ──── Tier-1 fast proxy → Tier-2 DFT confirmation (sharded, resumable, /tmp isolated)
Stage 3  Hard Technical QA ──── universal_qa.py (convergence, finite values, collisions, phase, recipe gates; FAIL = exit 1)
Stage 4  Mechanism & Controls ─ Positive/negative + same-composition polymorph dissection
Stage 5  Leak-Free Descriptors ─ Strict ground-state features + Nested chemsys Group-CV (ROC-AUC & PR-AUC)
Stage 6  Audit & Delivery ───── Approximation sensitivity (ISPIN/SOC/vdW/+U) + triple-format PRL figures & source data
```

---

## Two Operating Modes

1. **Mode A — Run a Domain Recipe**: Pick a built-in recipe, scaffold a campaign with `ingest_recipe.py`, wire your calculator in `evaluator.py`, and execute Stages 0–6 via `run_hts.py`.
2. **Mode B — Ingest Any HTS Paper or Existing Lab Codebase → Recipe**: Feed a published HTS paper or existing script directory to your Agent using [`ingest-paper-to-recipe.md`](./skills/universal-hts/references/ingest-paper-to-recipe.md) to automatically extract its `recipe.yaml`, `BaseHTSEvaluator` plugin, and regression tests.

---

## Built-In Domain Recipes

| Recipe | Domain | Tier-1 Fast Proxy | Tier-2 First-Principles | Target Metric |
| :--- | :--- | :--- | :--- | :--- |
| [`finite_temp_bandgap.yaml`](./skills/universal-hts/references/recipes/finite_temp_bandgap.yaml) | Finite-T Semiconductor Band Gaps | `MatterSim NPT+TDEP+A-SDM` + `Uni-HamGNN` | `VASP PAW (ICORELEVEL=1, LORBIT=11)` | $\Delta E_g(100\to 500\text{ K})$ |
| [`thermoelectric_zt.yaml`](./skills/universal-hts/references/recipes/thermoelectric_zt.yaml) | Thermoelectrics | `MLIP` Debye/Grüneisen Slack proxy | `VASP + Phono3py / ShengBTE` | $\kappa_L$ (W/mK) & $ZT$ |
| [`solid_electrolyte.yaml`](./skills/universal-hts/references/recipes/solid_electrolyte.yaml) | Solid-State Electrolytes | `BVSE` + `MLIP` NVT-MD diffusivity | `VASP AIMD / CI-NEB` | Migration barrier $E_a$ (eV) |
| [`ferroelectric_polar.yaml`](./skills/universal-hts/references/recipes/ferroelectric_polar.yaml) | Ferroelectrics | Polar point-group + `MLIP` switching barrier | `VASP Berry Phase (LCALCPOL)` | Polarization $P_s$ ($\mu\text{C/cm}^2$) |
| [`2d_magnetism.yaml`](./skills/universal-hts/references/recipes/2d_magnetism.yaml) | 2D Magnetic Monolayers | Exfoliation + collinear spin splitting | `VASP +U + SOC` MAE & Heisenberg MC | Curie $T_C$ (K) |
| [`catalysis_adsorption.yaml`](./skills/universal-hts/references/recipes/catalysis_adsorption.yaml) | Heterogeneous Catalysis | `MLIP` slab relaxation | `VASP (ISPIN, vdW-D3, ZPE)` | $|\Delta G_{\text{ads}} - \Delta G_{\text{opt}}|$ (eV) |
| [`_template.yaml`](./skills/universal-hts/references/recipes/_template.yaml) | Any New Property | Custom | Custom | User-defined |

> **Companion Specialist Skills**: Pairs seamlessly with [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills) (`ftbg-hts`, `tb-mechanism-decomp`, `phys-descriptor-audit`, `prl-figure-studio`) for Stages 4–6.

---

## Engineering Highlights (`v2.3.0` — Case-Driven Hardening & Golden Benchmarks)

- **Verified Distilled Literature Case #1 ([`seko_2015_prl_kappa_l`](./skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/README.md))**: Full Mode-B distillation of Seko *et al.* (*PRL* **115**, 205901, 2015) / Togo *et al.* (*PRB* **91**, 094306, 2015) with 10 portable Materials Project golden sentinel CIFs (`0.8–285 W/mK`) and a real `MatterSim + Phonopy Slack + Phono3py 3-phonon BTE` evaluator (**Recall 1.00, Specificity 1.00**, Proxy-vs-BTE `log10_mae = 0.29`, $\rho = 0.88$, `G0–G6` QA **PASS**).
- **Stage -1 Materials Project Fetcher (`fetch_structures.py`)**: Pull CIF pools or sentinel sets cleanly by `mp-id`, formula, band gap, or hull energy using `MP_API_KEY` from environment variables only (never hardcoded).
- **Recipe-Driven 3-Tier Dependency Probe & Safe Bootstrap (`check_env.py --recipe`)**: Every recipe declares its exact dependencies across 3 safety tiers — Tier 1 lightweight Python packages (auto-installable into isolated `<slug>/.venv` via `--install-python --venv`), Tier 2 heavy MLIP/model weights (never downloaded silently; requires explicit `--confirm-heavy`), and Tier 3 licensed DFT/HPC binaries (`VASP`/`POTCAR`/`QE`; probed via `PATH`/env vars with `--write-env-template` and Slurm HPC script handoff).
- **Multi-Order Sentinel Calibration & `G0–G6` Hard QA Gates**: Supports both linear MAE and multi-order `log10_mae` + Spearman $\rho$ (plus external `reference_value` checks), threshold-centered gray-zone detection (`|val - threshold| <= gray_zone_abs`), scalar diagnostics flattening, and optional `G6_DYNAMIC_STABILITY` (`min_phonon_freq_THz`).
- **Strict Physical-Metric Contracts (`MetricContractError`)**: Every evaluator explicitly declares `SUPPORTED_METRICS` (`ase_mlip`: `energy_per_atom_eV`; `vasp_hpc`/`qe_hpc`: `band_gap_eV`, `total_energy_eV`; `builtin_demo`: `--allow-demo` dry-run only). Static DFT plugins can NEVER mislabel a band gap as polarization or thermal conductivity, and scaffolded `evaluator.py` skeletons raise `NotImplementedError` until real domain physics is wired.
- **Stoichiometry + Geometry Pool Deduplication & Fingerprint-Validated Atomic Checkpoints**: Stage 0 preserves distinct stoichiometries (`Si2O3` vs `Si3O2`) and same-spacegroup polymorphs; Stage 2 binds SHA-256 fingerprints with relative CIF path resolution, atomic `os.replace()`, and lock-free deferred `run_hts.py merge`.
- **Zero-Dependency Dashboard, Audit Report & Pinned Release `.zip`**: Interactive live Web / offline HTML dashboard, automatic polymorph switch discovery (`qa/audit_log.md`), and automated GitHub Releases packaging. *(Deep Wannier decomposition, nested `chemsys` Group-CV modeling, and PRL vector figures are delegated to companion skills in [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills).)*

---

## Self-Check & Tests

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/check_env.py --recipe skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/recipe.yaml
python3 scripts/package_release.py
```
