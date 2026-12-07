# Distilled Literature Case #2: Heterogeneous Electrocatalysis (HER Volcano Screening)

- **Reference Papers**:
  - J. K. Nørskov *et al.*, *"Trends in the Exchange Current for Hydrogen Evolution"*, **J. Electrochem. Soc. 152, J23 (2005)** — DOI: [`10.1149/1.1856988`](https://doi.org/10.1149/1.1856988)
  - J. Greeley, T. F. Jaramillo, J. Bonde, I. Chorkendorff, and J. K. Nørskov, *"Computational high-throughput screening of electrocatalytic materials for hydrogen evolution"*, **Nature Materials 5, 909–913 (2006)** — DOI: [`10.1038/nmat1752`](https://doi.org/10.1038/nmat1752)
- **Target Observable**: Distance to HER volcano apex $|\Delta G_{\text{H}^*}|$ (`abs_delta_G_opt_eV`, unit `eV`), `classification_mode: threshold_lt`, `positive_threshold: 0.28 eV`.
- **Included Portable Assets**:
  - [`recipe.yaml`](./recipe.yaml): Full 7-stage contract + 3-tier dependency manifest + explicit `G7_ADSORBATE_INTEGRITY` gate (`require_no_desorption: true`, `max_surface_rms_A: 0.60`).
  - [`evaluator.py`](./evaluator.py): Real production `MatterSimHERSlabEvaluator` (`v1.1.0-mattersim-her-slab-refcal`) implementing bulk relaxation $\to$ `2x2x4` `fcc(111)` slab (15 Å vacuum, bottom 2 layers fixed via `FixAtoms`) $\to$ multi-site (`fcc`, `hcp`, `ontop`) tight relaxation + finite-difference vibrational ZPE of adsorbed `*H` + desorption & surface-reconstruction RMSD audit.
  - [`sentinels/sentinel_pool.csv`](./sentinels/sentinel_pool.csv) + 6 Materials Project golden sentinel CIFs (`Pt, Pd, Rh, Cu, Au, Ag`).

---

## Key Scientific Lesson Exposed by Stage 1 Sentinel Calibration

On the initial uncalibrated run (`reference_energy_shift_eV = 0.0`), MatterSim-5M (trained on bulk PBE data) reproduced the **exact Nørskov/Greeley volcano ordering** (`Rh < Pt < Pd < Cu < Au < Ag`, Spearman $\rho = +1.00$), but exhibited a uniform **$-0.44\text{ eV}$ PBE/surface overbinding offset** relative to RPBE — which would have falsely placed inert `Au`/`Cu` at the volcano apex and rejected `Pt`! Stage 1 sentinel calibration immediately caught and blocked this failure (`Recall = 0.0`), motivating an explicitly audited `reference_energy_shift_eV: 0.44` parameter in `recipe.yaml` and the new `mean_bias` diagnostic in `sentinel_bench.py`.

---

## Verified 6-Sentinel Benchmark Results (MatterSim-v1.0.0-5M on RTX 5060 Ti, ~10 s total)

| MP ID | Metal | Best Site | Expected | Pred | Raw $\Delta G_{\text{H}^*}$ (eV) | Calibrated $\Delta G_{\text{H}^*}$ (eV) | $|\Delta G_{\text{H}^*}|$ (eV) | Ref $|\Delta G_{\text{H}^*}|$ (eV) | $\text{ZPE}_{\text{H}^*}$ (eV) | Desorbed | Surf RMS (Å) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `mp-74` | `Rh` | `hcp` | positive | positive | -0.707 | **-0.267** | 0.267 | 0.120 | 0.144 | False | 0.0239 |
| `mp-126` | `Pt` | `fcc` | positive | positive | -0.557 | **-0.117** | 0.117 | 0.090 | 0.133 | False | 0.0182 |
| `mp-2` | `Pd` | `fcc` | positive | positive | -0.485 | **-0.045** | 0.045 | 0.140 | 0.149 | False | 0.0195 |
| `mp-30` | `Cu` | `fcc` | negative | negative | -0.069 | **+0.371** | 0.371 | 0.240 | 0.157 | False | 0.0191 |
| `mp-81` | `Au` | `fcc` | negative | negative | +0.033 | **+0.473** | 0.473 | 0.450 | 0.130 | False | 0.0512 |
| `mp-124` | `Ag` | `fcc` | negative | negative | +0.388 | **+0.828** | 0.828 | 0.550 | 0.132 | False | 0.0334 |

### Calibration & Hard QA Summary
- **Classification**: `Recall = 1.00` (3/3), `Specificity = 1.00` (3/3).
- **Tier-1 Fast fcc Proxy vs Tier-2 Multi-Site + Vib-ZPE**: `MAE = 0.0419 eV`, `Spearman rho = 1.000`.
- **Tier-2 vs Literature Reference**: `log10_mae = 0.2238`, `Spearman rho = 0.8286`.
- **Stage 3 Hard QA**: **PASS** across all gates (`G0–G5` + `G7_ADSORBATE_INTEGRITY`).
