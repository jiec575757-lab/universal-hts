# Distilled Literature Case #3: Solid-State Li-Ion Electrolytes (Multi-T NVT-MD Diffusion)

- **Reference Papers**:
  - L. Kahle, A. Marcolongo, and N. Marzari, *"High-throughput computational screening for solid-state Li-ion conductors"*, **Energy & Environmental Science 13, 928–948 (2020)** — DOI: [`10.1039/C9EE02457C`](https://doi.org/10.1039/C9EE02457C)
  - A. D. Sendek *et al.*, *"Holistic computational structure screening of more than 12,000 candidates for solid lithium-ion conductor materials"*, **Energy & Environmental Science 10, 306–320 (2017)** — DOI: [`10.1039/C6EE02697D`](https://doi.org/10.1039/C6EE02697D)
- **Target Observable**: Li-ion migration activation barrier $E_a$ (`migration_barrier_eV`, unit `eV`), `classification_mode: threshold_lt`, `positive_threshold: 0.50 eV`.
- **Included Portable Assets**:
  - [`recipe.yaml`](./recipe.yaml): Full 7-stage contract + 3-tier dependency manifest + mandatory `G8_HOST_FRAMEWORK_STABILITY` melting guard (`max_host_rmsd_A: 1.50`).
  - [`evaluator.py`](./evaluator.py): Real production `MatterSimLiDiffusionEvaluator` (`v1.0.0-mattersim-nvt-md`) implementing bulk relaxation $\to$ vacancy-seeded supercell $\to$ Tier-1 1000 K short Langevin NVT-MD proxy $\to$ Tier-2 multi-temperature (700/900/1100 K) Langevin NVT-MD, host-COM drift-corrected unwrapped sliding-window MSD, Arrhenius $E_a$ fit (with Kahle *EES* 2020 no-diffusion lower bound), Nernst-Einstein $\sigma_{300\text{ K}}$, and host-framework maximum RMSD audit.
  - [`sentinels/sentinel_pool.csv`](./sentinels/sentinel_pool.csv) + 5 Materials Project golden sentinel CIFs (`Li3N`, `Li3PS4`, `Li3InCl6`, `Li2O`, `LiF`).

---

## Verified 5-Sentinel Benchmark Results (MatterSim-v1.0.0-5M on RTX 5060 Ti)

Executed end-to-end via `run_hts.py sentinel` + `run_hts.py qa`:

| MP ID | Formula | SG | Expected | Pred | Tier-1 $E_a$ (eV) | Tier-2 $E_a$ (eV) | Ref $E_a$ (eV) | $\text{MSD}_{\text{Li}}$ @ 1100 K (Å²) | Host RMSD (Å) | Fit Mode | $\sigma_{300\text{ K}}$ (mS/cm) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: |
| `mp-985583` | `Li3PS4` | `Pnma` | positive | positive | 0.230 | **0.174** | 0.300 | 4.158 | 0.685 | `arrhenius_fit` | `5.19e+01` |
| `mp-1111288` | `Li3InCl6` | `Fm-3m` | positive | positive | 0.233 | **0.194** | 0.330 | 4.914 | 0.845 | `effective_multi_T_fallback` | `3.88e+01` |
| `mp-2341` | `Li3N` | `P6_3/mmc` | positive | positive | 0.738 | **0.368** | 0.250 | 0.627 | 0.362 | `single_T_high_diffusive` | `3.59e-01` |
| `mp-1960` | `Li2O` | `Fm-3m` | negative | negative | 0.738 | **0.811** | 0.720 | 0.300 | 0.329 | `no_diffusion_lower_bound` | `1.19e-08` |
| `mp-1138` | `LiF` | `Fm-3m` | negative | negative | 0.738 | **0.811** | 0.850 | 0.240 | 0.408 | `no_diffusion_lower_bound` | `8.69e-09` |

### Calibration & Hard QA Summary
- **Classification**: `Recall = 1.00` (3/3), `Specificity = 1.00` (2/2).
- **Tier-1 1000 K Proxy vs Tier-2 Multi-T Arrhenius MD**: `MAE = 0.1223 eV`, `log10_mae = 0.1170`, `Spearman rho = 0.9177`.
- **Tier-2 vs Literature Reference**: `log10_mae = 0.1414` (~1.38× mean factor error).
- **Stage 3 Hard QA**: **PASS** across all gates (`G0–G5` + `G8_HOST_FRAMEWORK_STABILITY` — all 5 host sublattices remained solid with `Host RMSD <= 0.85 Å < 1.50 Å`).
