# Distilled Literature Case #1: Low Lattice Thermal Conductivity Screening

- **Reference Papers**:
  - A. Seko, A. Togo, H. Hayashi, K. Tsuda, L. Chaput, and I. Tanaka, *"Prediction of Low-Thermal-Conductivity Compounds with First-Principles Anharmonic Lattice-Dynamics Calculations and Bayesian Optimization"*, **Phys. Rev. Lett. 115, 205901 (2015)** — DOI: [`10.1103/PhysRevLett.115.205901`](https://doi.org/10.1103/PhysRevLett.115.205901)
  - A. Togo, L. Chaput, and I. Tanaka, *"Distributions of phonon lifetimes in Brillouin zones"*, **Phys. Rev. B 91, 094306 (2015)** — DOI: [`10.1103/PhysRevB.91.094306`](https://doi.org/10.1103/PhysRevB.91.094306)
- **Target Observable**: Room-temperature lattice thermal conductivity $\kappa_L(300\text{ K})$ (`kappa_L_300K_WmK`, unit `W/(m*K)`), `classification_mode: threshold_lt`, `positive_threshold: 5.0 W/(m*K)`.
- **Included Portable Assets**:
  - [`recipe.yaml`](./recipe.yaml): Full 7-stage contract + 3-tier dependency manifest.
  - [`evaluator.py`](./evaluator.py): Real production `MatterSimKappaLEvaluator` (`v1.1.0-mattersim-phono3py-asr`) implementing Tier-1 **MatterSim + Phonopy QHA Slack** proxy and Tier-2 **MatterSim + Phono3py 3-phonon RTA BTE** with perpendicular-height supercell sizing and FC2/FC3 acoustic sum rule (ASR) symmetrization.
  - [`sentinels/sentinel_pool.csv`](./sentinels/sentinel_pool.csv) + 10 Materials Project golden sentinel CIFs in `sentinels/cifs/`.

---

## Verified 10-Sentinel Benchmark Results (MatterSim-v1.0.0-5M on RTX 5060 Ti)

Executed end-to-end via `run_hts.py sentinel` + `run_hts.py qa` (total wall time ~80 s for all 10 crystals):

| MP ID | Formula | SG | Expected | Pred | Tier-1 Slack (W/mK) | Tier-2 Phono3py BTE (W/mK) | Exp. Ref (W/mK) | $\Theta_a$ (K) | $\gamma$ | $f_{\min}$ (THz) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `mp-22914` | `CuCl` | `F-43m` | positive | positive | 1.05 | **1.62** | 0.80 | 131.1 | 1.55 | -0.000 |
| `mp-22922` | `AgCl` | `Fm-3m` | positive | positive | 0.15 | **0.20** | 1.10 | 89.5 | 2.73 | -0.145 |
| `mp-2201` | `PbSe` | `Fm-3m` | positive | positive | 0.14 | **0.50** | 2.00 | 80.4 | 3.51 | -0.000 |
| `mp-19717` | `PbTe` | `Fm-3m` | positive | positive | 0.16 | **0.64** | 2.20 | 76.6 | 3.38 | -0.264 |
| `mp-23251` | `KBr` | `Fm-3m` | positive | positive | 0.27 | **0.12** | 3.40 | 92.0 | 2.12 | -0.372 |
| `mp-10695` | `ZnS` | `F-43m` | negative | negative | 29.88 | **49.33** | 27.00 | 233.2 | 0.70 | -0.000 |
| `mp-2534` | `GaAs` | `F-43m` | negative | negative | 37.96 | **31.34** | 46.00 | 211.6 | 0.67 | 0.000 |
| `mp-1265` | `MgO` | `Fm-3m` | negative | negative | 23.65 | **46.67** | 53.00 | 565.9 | 1.65 | -0.000 |
| `mp-149` | `Si` | `Fd-3m` | negative | negative | 92.78 | **105.21** | 148.00 | 412.2 | 0.71 | -0.000 |
| `mp-661` | `AlN` | `P6_3mc` | negative | negative | 95.56 | **263.51** | 285.00 | 488.5 | 0.50 | -0.000 |

### Calibration & Hard QA Summary
- **Classification**: `Recall = 1.00` (5/5), `Specificity = 1.00` (5/5) — clean ~20× separation between low-$\kappa_L$ hits ($\le 1.62$ W/mK) and high-$\kappa_L$ controls ($\ge 31.34$ W/mK).
- **Tier-1 Slack vs Tier-2 Phono3py BTE**: `log10_mae = 0.2918` (~1.96× mean factor error across 3 orders of magnitude), `Spearman rho = 0.8788`.
- **Tier-2 MLIP-BTE vs Experimental Reference**: `log10_mae = 0.4296`, `Spearman rho = 0.7697` (known physical boundary: non-NAC MLIP-BTE underestimates soft polar halides like `KBr`/`AgCl` where long-range Born-charge LO-TO splitting and 4-phonon renormalization matter; top hits should undergo VASP DFT + NAC confirmation).
- **Stage 3 Hard QA**: **PASS** across all 7 gates (`G0_NONEMPTY_TIER2` through `G6_DYNAMIC_STABILITY`).

---

## Re-Run Locally

```bash
S=<skill>/scripts
CASE=<skill>/references/literature_cases/seko_2015_prl_kappa_l

python3 $S/check_env.py --recipe $CASE/recipe.yaml
python3 $S/run_hts.py sentinel \
  --recipe $CASE/recipe.yaml \
  --sentinel-csv $CASE/sentinels/sentinel_pool.csv \
  --evaluator $CASE/evaluator.py \
  --out-dir /tmp/seko2015_sentinel
python3 $S/run_hts.py qa \
  --recipe $CASE/recipe.yaml \
  --results-csv /tmp/seko2015_sentinel/sentinel_master.csv \
  --out-dir /tmp/seko2015_sentinel/qa
```
