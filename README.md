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

## Engineering Highlights (`v2.0.0`)

- **4 Built-In Evaluator Plugins**: `builtin_demo` (zero-dependency dry run), `ase_mlip` (EMT / LJ / MatterSim / MACE real relaxation), `vasp_hpc` (`ICORELEVEL=1`, `LORBIT=11`, auto `ALGO=All` retry & `WAVECAR`/`CHGCAR` hygiene), `qe_hpc` (`pw.x` `disk_io='none'` & `tmp_out` cleanup) — or drop in any custom `BaseHTSEvaluator` Python file.
- **Zero-Dependency Live Web & Offline HTML Dashboard**: Run `run_hts.py dashboard --project <slug>` for a live browser dashboard (7-stage progress strip, funnel attrition bars, sentinel calibration KPIs, hard QA traffic lights, discovered polymorph switches, searchable material table), or `--export-html qa/dashboard.html` on headless HPC clusters.
- **Production Slurm Array Generator**: `run_hts.py submit` emits ready-to-submit `.slurm` array scripts with node-local `/tmp` scratch isolation, `trap` cleanup, PMI/MPI env stripping, and per-material JSON checkpoint resumption.
- **Automated Scientific Audit**: `run_hts.py report` automatically discovers same-composition polymorph switches, gray-zone counts, and writes a reviewer-grade `qa/audit_log.md`.
- **Pinned Release `.zip`**: Every Git tag automatically validates, tests, and publishes a clean `universal-hts-<version>.zip` to GitHub Releases.

---

## Self-Check & Tests

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 scripts/package_release.py
```
