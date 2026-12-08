<div align="center">

# Universal HTS

**A full-stack, production-grade [Agent Skill](https://agentskills.io) that turns computational high-throughput materials screening (Stages -1 to 6) into one fixed paradigm with zero-key database fetching, pluggable recipes, leak-free `chemsys` Group-CV, APS/PRL vector figures, and a zero-dependency dashboard.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](./LICENSE)
[![Spec: SKILL.md](https://img.shields.io/badge/spec-SKILL.md-black?style=flat-square)](https://agentskills.io)
[![Recipes: 10](https://img.shields.io/badge/domain%20recipes-10-orange.svg?style=flat-square)](#built-in-domain-recipes-10-domains--800-paper-knowledge-base)
[![Verified Cases: 5](https://img.shields.io/badge/verified%20cases-5-teal.svg?style=flat-square)](#engineering-highlights-v270--800-paper-knowledge-base--5-cross-morphology-benchmarks)
[![Literature Atlas: Live](https://img.shields.io/badge/Literature%20Atlas-Online%20800%20Papers-235b4b?style=flat-square)](https://jiec575757-lab.github.io/hts-literature-atlas/)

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

## Built-In Domain Recipes (10 Domains + 800-Paper Knowledge Base)

| Recipe | Domain (KB ID) | Tier-1 Fast Proxy | Tier-2 First-Principles | Target Metric |
| :--- | :--- | :--- | :--- | :--- |
| [`phase_stability_hull.yaml`](./skills/universal-hts/references/recipes/phase_stability_hull.yaml) | Phase Stability & Convex Hull (`D01`) | `MLIP` relax + `pymatgen` hull | `VASP PBE/r2SCAN` convex hull | $E_{\text{hull}} < 50$ meV/atom |
| [`alloy_mechanics.yaml`](./skills/universal-hts/references/recipes/alloy_mechanics.yaml) | Alloys & Mechanics (`D02`) | `MLIP` finite-strain $C_{ij}$ | `VASP IBRION=6` elastic tensor | Shear modulus $G_{\text{VRH}}$ (GPa) |
| [`finite_temp_bandgap.yaml`](./skills/universal-hts/references/recipes/finite_temp_bandgap.yaml) | Finite-T Semiconductor Band Gaps (`D03`) | `MatterSim NPT+TDEP+A-SDM` + `Uni-HamGNN` | `VASP PAW (ICORELEVEL=1, LORBIT=11)` | $\Delta E_g(100\to 500\text{ K})$ |
| [`photovoltaic_bandgap.yaml`](./skills/universal-hts/references/recipes/photovoltaic_bandgap.yaml) | Photovoltaics & Double Perovskites (`D04`) | `PBE` gap + parity screen | `VASP HSE06+SOC` & SLME | Direct gap $E_g \in [1.0, 1.8]$ eV |
| [`thermoelectric_zt.yaml`](./skills/universal-hts/references/recipes/thermoelectric_zt.yaml) | Thermoelectrics (`D05`) | `MLIP` Debye/Grüneisen Slack proxy | `VASP + Phono3py / ShengBTE` | $\kappa_L$ (W/mK) & $ZT$ |
| [`2d_magnetism.yaml`](./skills/universal-hts/references/recipes/2d_magnetism.yaml) | 2D Magnetic Monolayers (`D06`) | 2D exfoliation + multi-config `FM/AFM` | `GPAW/VASP +U + SOC` MAE & $J$ | Curie $T_C$ (K) |
| [`ferroelectric_polar.yaml`](./skills/universal-hts/references/recipes/ferroelectric_polar.yaml) | Ferroelectrics (`D07`) | Paired nonpolar/polar `MLIP` + Born $Z^*$ | `VASP Berry Phase (LCALCPOL)` (`G9`) | Polarization $P_s$ ($\mu\text{C/cm}^2$) |
| [`superconductor_topological.yaml`](./skills/universal-hts/references/recipes/superconductor_topological.yaml) | Superconductors & Quantum (`D08`) | $N(E_F)$ + `MLIP` Debye $\omega_D$ | `QE DFPT` Eliashberg / Allen-Dynes | Superconducting $T_C$ (K) |
| [`solid_electrolyte.yaml`](./skills/universal-hts/references/recipes/solid_electrolyte.yaml) | Solid-State Electrolytes (`D09`) | `BVSE` + `MLIP` NVT-MD (`G8` guard) | `VASP AIMD / CI-NEB` | Migration barrier $E_a$ (eV) |
| [`catalysis_adsorption.yaml`](./skills/universal-hts/references/recipes/catalysis_adsorption.yaml) | Heterogeneous Catalysis (`D10`) | `MLIP` slab + adsorbate ZPE (`G7`) | `VASP (ISPIN, vdW-D3, ZPE)` | $|\Delta G_{\text{ads}} - \Delta G_{\text{opt}}|$ (eV) |
| [`_template.yaml`](./skills/universal-hts/references/recipes/_template.yaml) | Any New Property (`D11/D12/...`) | Custom | Custom | User-defined |

> **Companion Specialist Skills**: Pairs seamlessly with [`matphys-skills`](https://github.com/jiec575757-lab/matphys-skills) (`ftbg-hts`, `tb-mechanism-decomp`, `phys-descriptor-audit`, `prl-figure-studio`) for deep Wannier90/LOBSTER microscopic closure.

---

## Engineering Highlights (`v2.8.1` — 800-Paper Knowledge Base & 5 Cross-Morphology Benchmarks)

- **800-Paper HTS Literature Knowledge Base & Interactive Mind Map ([`knowledge_base/`](./knowledge_base/README.md))**: Includes the curated 2010–2025 SQLite catalog (`HTS_literature_800.sqlite`, 12 domains × 107 directions × 36 curated workflows × 62 sentinels), standalone interactive HTML mind map (`HTS_literature_mindmap.html`), and a distilled 51 KB Agent index ([`literature_knowledge_index.yaml`](./skills/universal-hts/references/literature_knowledge_index.yaml)) queryable instantly via `run_hts.py knowledge --domain D07`.
- **5 Verified Cross-Morphology Literature Cases ([`references/literature_cases/`](./skills/universal-hts/references/literature_cases/INDEX.md))**:
  1. **3D Anharmonic Phonons** ([`seko_2015_prl_kappa_l`](./skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/README.md), *PRL* 2015): 10 MP sentinels (`0.8–285 W/mK`), `MatterSim + Phonopy Slack + Phono3py BTE` (**Recall 1.00, Spec 1.00**, `log10MAE = 0.29`, `G0–G6` PASS).
  2. **Catalytic Surface Slabs** ([`norskov_2005_her_volcano`](./skills/universal-hts/references/literature_cases/norskov_2005_her_volcano/README.md), *JES* 2005 / *Nature Mater.* 2006): 6 MP metals, `MatterSim fcc(111) + Multi-Site + Vib ZPE` (**Recall 1.00, Spec 1.00**, `MAE = 0.042 eV`, $\rho = 1.00$, `G0–G5, G7` PASS).
  3. **High-T Solid-Electrolyte MD** ([`kahle_2020_solid_electrolyte_md`](./skills/universal-hts/references/literature_cases/kahle_2020_solid_electrolyte_md/README.md), *EES* 2020 / 2017): 5 MP Li crystals, `MatterSim Multi-T NVT-MD + MSD Arrhenius` (**Recall 1.00, Spec 1.00**, `MAE = 0.122 eV`, $\rho = 0.92$, `G0–G5, G8` PASS).
  4. **Paired Nonpolar/Polar Ferroelectrics** ([`smidt_2020_ferroelectric_pairs`](./skills/universal-hts/references/literature_cases/smidt_2020_ferroelectric_pairs/README.md), *Sci. Data* 2020 / *PRB* 2018): Paired `high_symmetry` ↔ `polar` endpoints (`BaTiO3`, `PbTiO3`, `LiNbO3`, `BiFeO3`) + 10-point MatterSim-5M paths (**Recall 1.00, Spec 1.00**, `log10MAE = 0.042`, $\rho = 0.94$, `G0–G5, G9` PASS with `BiFeO3 #90` metallic path cleanly intercepted at Tier-1).
  5. **2D Multi-Spin Magnetic Monolayers** ([`torelli_2020_2d_magnetic_tc`](./skills/universal-hts/references/literature_cases/torelli_2020_2d_magnetic_tc/README.md), *npj Comput. Mater.* 2020): Bond-graph BFS 2D exfoliation + MatterSim-5M relaxation + standardized multi-configuration spin branches (`FM_z`/`FM_x`/`AFM_z`/`NM`) + Torelli-Olsen Mermin-Wagner $T_C$ (**Recall 1.00, Spec 1.00**, `log10MAE = 0.057`, $\rho = 1.00$, `G0–G5` PASS).
- **10-Domain Offline Reference Benchmark Library ([`references/golden_sentinels/`](./skills/universal-hts/references/golden_sentinels/INDEX.md))**: **67 canonical CIFs** (57 MP structures + 10 Smidt 2020 paired endpoints) with literature ground truth, auto-populated by `ingest_recipe.py`.
- **Thermodynamic Convex-Hull CLI (`run_hts.py hull`), Multi-Configuration Branches & `G0–G10` Hard QA**: `pymatgen.analysis.phase_diagram` $E_{\text{hull}}$ computation + `G10_THERMODYNAMIC_STABILITY`, `G9_POLAR_BRANCH_CONTINUITY` metallic-path/branch-jump guard, and `BaseHTSEvaluator.build_configuration_summary`.
- **Stage 5 Leak-Free `chemsys` Group-CV + SHAP Attribution (`run_hts.py descriptors`) & Stage 6 APS/PRL Vector Figures (`run_hts.py plot`)**: Extracts pure 0 K crystallographic descriptors with true periodic-image coordination, runs zero-leakage Nested `StratifiedGroupKFold(groups=chemsys)` reporting BOTH `ROC-AUC` and `PR-AUC`, exports SHAP / permutation+linear `feature_attributions.csv`, and renders 600-dpi PNG + Type-42 PDF + editable SVG figures.
- **Stage -1 Zero-Key Public Fetcher (`run_hts.py fetch`) & Step 0 3-Tier Safe Bootstrap (`check_env.py --recipe`)**: Fetches CIFs from OPTIMADE (zero key), Materials Project, or JARVIS; safely probes/installs Tier 1/2/3 dependencies without polluting global Python.

---

## Self-Check & Tests

```bash
python3 scripts/validate_repo.py
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/check_env.py --recipe skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l/recipe.yaml
python3 scripts/package_release.py
```
