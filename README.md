<div align="center">

# Universal HTS

**A full-stack, production-grade [Agent Skill](https://agentskills.io) that turns computational high-throughput materials screening (Stages -1 to 6) into one fixed paradigm with zero-key database fetching, pluggable recipes, leak-free `chemsys` Group-CV, APS/PRL vector figures, and a zero-dependency dashboard.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](./LICENSE)
[![Spec: SKILL.md](https://img.shields.io/badge/spec-SKILL.md-black?style=flat-square)](https://agentskills.io)
[![Recipes: 6](https://img.shields.io/badge/domain%20recipes-6-orange.svg?style=flat-square)](#built-in-domain-recipes)
[![Verified Cases: 3](https://img.shields.io/badge/verified%20PRL%2FEES%20cases-3-teal.svg?style=flat-square)](#engineering-highlights-v260--full-stack-stages--1-to-6)

[English](./README.md) · [简体中文](./README.zh-CN.md)

</div>

---

### Verified Across 4 Physical Morphologies (Real MatterSim-5M Benchmarks + Live Dashboard)

<p align="center">
  <img src="./docs/assets/universal_hts_benchmarks.png" alt="APS/PRL 3-Panel Cross-Morphology Benchmarks (3D Phonons, Catalytic Slabs, Solid-Electrolyte MD)" width="96%"/>
  <br/>
  <em>APS/PRL 600-dpi benchmark overview rendered directly by <code>universal-hts</code>: (a) 3D anharmonic phonons (Seko PRL 2015), (b) catalytic HER surface slabs (Nørskov 2005 / Greeley Nature Mater. 2006), and (c) high-T solid-electrolyte MD with G8 melting guard (Kahle EES 2020) — all achieving Recall 1.00, Specificity 1.00, and Hard QA PASS.</em>
</p>

<p align="center">
  <img src="./docs/assets/dashboard_preview.png" alt="Universal HTS Zero-Dependency Interactive Dashboard" width="92%"/>
  <br/>
  <em>Real standalone offline HTML dashboard exported by <code>run_hts.py report --export-dashboard</code> on the Seko (PRL 2015) 10-sentinel campaign.</em>
</p>

---

## 30-Second Quick Start

Send this repository link to **Antigravity, Claude Code, Cursor, Codex CLI, or Gemini CLI**, and say:

> **"Install the `universal-hts` skill from `https://github.com/jiec575757-lab/universal-hts`, then run a high-throughput screening workflow for my CIF structures (or fetch structures from OPTIMADE/MP and ingest this HTS paper into a reusable recipe)."**

Or run the **one-command 7-stage quickstart** locally right after cloning (no API key or GPU required for fast walkthrough; pass `--full-gpu` for real MatterSim + Phono3py):

```bash
git clone https://github.com/jiec575757-lab/universal-hts.git && cd universal-hts
sh examples/quickstart_seko2015.sh            # ~5 s CPU walkthrough -> opens QA, Group-CV, PRL figures & dashboard.html
# sh examples/quickstart_seko2015.sh --full-gpu  # Real MatterSim-5M + Phono3py 10-sentinel benchmark
```

Or install the Skill directly:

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

## Engineering Highlights (`v2.6.0` — Full-Stack Stages -1 to 6)

- **Built-In Stage 5 Leak-Free `chemsys` Group-CV (`run_hts.py descriptors`) & Stage 6 APS/PRL Vector Figure Studio (`run_hts.py plot`)**: Extracts pure 0 K crystallographic descriptors with true periodic-image coordination (`ase.neighborlist.neighbor_list`, never single-image `mic=True`), runs Nested `StratifiedGroupKFold(groups=chemsys)` with zero-leakage assertion reporting BOTH `ROC-AUC` and `PR-AUC (AP)` + strict polymorph ranking (`min(Pos) > max(Neg)`), and renders 600-dpi PNG + Type-42 PDF + editable SVG figures with automated figure QA.
- **3 Verified Cross-Morphology Literature Cases ([`references/literature_cases/`](./skills/universal-hts/references/literature_cases/INDEX.md))**:
  1. **3D Anharmonic Phonons** ([`seko_2015_prl_kappa_l`](./skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/README.md), *PRL* 2015): 10 MP sentinels (`0.8–285 W/mK`), `MatterSim + Phonopy Slack + Phono3py BTE` (**Recall 1.00, Spec 1.00**, `log10MAE = 0.29`, `G0–G6` PASS).
  2. **Catalytic Surface Slabs** ([`norskov_2005_her_volcano`](./skills/universal-hts/references/literature_cases/norskov_2005_her_volcano/README.md), *JES* 2005 / *Nature Mater.* 2006): 6 MP metals, `MatterSim fcc(111) + Multi-Site + Vib ZPE` (**Recall 1.00, Spec 1.00**, `MAE = 0.042 eV`, $\rho = 1.00$, `G0–G5, G7` PASS).
  3. **High-T Solid-Electrolyte MD** ([`kahle_2020_solid_electrolyte_md`](./skills/universal-hts/references/literature_cases/kahle_2020_solid_electrolyte_md/README.md), *EES* 2020 / 2017): 5 MP Li crystals, `MatterSim Multi-T NVT-MD + MSD Arrhenius` (**Recall 1.00, Spec 1.00**, `MAE = 0.122 eV`, $\rho = 0.92$, `G0–G5, G8` PASS).
- **Stage -1 Unified Public Structure Fetcher (`run_hts.py fetch`)**: Fetch crystal CIF pools directly from **OPTIMADE** (zero API key, zero extra pip deps — presets for `mp`, `oqmd`, `cod`, `aflow`, `mcloud`, `jarvis`), **Materials Project** (`mp-api` via `MP_API_KEY` env var), or **JARVIS-DFT** (`jarvis-tools` with automatic OPTIMADE fallback).
- **Offline 6-Domain Golden Sentinel Mini-DB ([`references/golden_sentinels/`](./skills/universal-hts/references/golden_sentinels/INDEX.md))**: 29 canonical MP crystal CIFs + literature ground truth (~40 KB total), auto-populated by `ingest_recipe.py` for offline Stage 1 calibration.
- **Recipe-Driven 3-Tier Dependency Probe & Safe Bootstrap (`check_env.py --recipe`)**: Tier 1 lightweight Python packages (`--install-python --venv`), Tier 2 heavy MLIP/model weights (requires `--confirm-heavy`), and Tier 3 licensed DFT/HPC binaries (`--write-env-template` & Slurm HPC mode).
- **Vacuum-Aware 2D/Slab Dedup, Bias-Audited Sentinels & `G0–G8` Hard QA Gates**: Vacuum-thickness-invariant 2D/slab deduplication, signed `mean_bias` + multi-order `log10_mae` / Spearman $\rho$ calibration, strict `MetricContractError`, atomic SHA-256 checkpoints, and morphology-aware QA (`G6` phonon stability, `G7` adsorbate desorption/surface collapse, `G8` MD host-framework melting guard). *(Deep Wannier90/LOBSTER microscopic tight-binding closure remains available in [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills).)*

---

## Self-Check & Tests

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/check_env.py --recipe skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/recipe.yaml
python3 scripts/package_release.py
```
