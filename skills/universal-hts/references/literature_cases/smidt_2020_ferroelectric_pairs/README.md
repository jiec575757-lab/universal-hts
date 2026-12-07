# Smidt 2020 Ferroelectric Nonpolar/Polar Pair Benchmark (`smidt_2020_ferroelectric_pairs`)

- **Reference Literature**: T. E. Smidt *et al.*, *Scientific Data* **7**, 72 (2020) ([DOI: 10.1038/s41597-020-0407-9](https://doi.org/10.1038/s41597-020-0407-9)); K. F. Garrity, *Phys. Rev. B* **97**, 024115 (2018).
- **Morphology**: Paired nonpolar-to-polar bulk crystal endpoints + 10-point adiabatic interpolation path.
- **Engine Capabilities Exercised (`v2.7.0`)**:
  - Real MatterSim-5M MLIP paired energy well ($\Delta E = E_{\text{ref}} - E_{\text{polar}}$) matching Smidt 2020 VASP DFT within ~2.9 meV/atom MAE (`BaTiO3`: 9.56 vs 11.33, `LiNbO3`: 31.11 vs 30.78, `PbTiO3`: 41.36 vs 40.01, `BiFeO3 #89`: 173.89 vs 182.32 meV/atom);
  - Standardized multi-configuration branch diagnostics (`nonpolar_ref`, `path_midpoint`, `polar_endpoint`);
  - Same-branch Born effective-charge polarization integration ($|\Delta \mathbf{P}|$, $\mu\text{C/cm}^2$);
  - **`G9_POLAR_BRANCH_CONTINUITY`** hard QA gate cleanly intercepting metallic interpolation paths (`BiFeO3 #90`, `path_min_gap_eV = 0.0 < 0.01 eV`) at Tier-1 while passing all 6 insulating sentinels (`G0–G5, G9`: PASS).

## Verified Benchmark Result (`benchmark_results/`)
- **Stage 1 Sentinels**: `calibration_passed = True`, **Recall = 1.00**, **Specificity = 1.00**, `vsRef log10MAE = 0.042`, **Spearman $\rho = 0.94$**.
- **Stage 3 QA (`G0–G5, G9`)**: **ALL PASS** (`smidt-90-BiFeO3-metal` intercepted at Tier-1 and logged under `TIER1_REJECTED_SAFETY`).
- **Stage 5 Group-CV + Feature Attribution**: 6 unique `chemsys`, zero leakage, Linear `ROC-AUC = 1.00`, `PR-AUC = 1.00`.
