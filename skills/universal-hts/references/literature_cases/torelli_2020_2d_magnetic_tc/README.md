# Torelli 2020 2D Magnetic Monolayer $T_C$ Benchmark (`torelli_2020_2d_magnetic_tc`)

- **Reference Literature**: D. Torelli *et al.*, *npj Computational Materials* **6**, 158 (2020) ([DOI: 10.1038/s41524-020-00428-x](https://doi.org/10.1038/s41524-020-00428-x)); D. Torelli & T. Olsen, *2D Mater.* **6**, 015028 (2019).
- **Morphology**: Exfoliated 2D monolayers (+18 Å vacuum) + Multi-Configuration Spin Branches (`FM_out_of_plane`, `FM_in_plane`, `AFM_Neel_z`, `NM`).
- **Engine Capabilities Exercised (`v2.7.0`)**:
  - Automatic 2D monolayer exfoliation from layered 3D parent CIFs + MatterSim-5M MLIP relaxation with rigid-body COM drift subtraction;
  - **`BaseHTSEvaluator.build_configuration_summary`** standardizing multi-configuration spin branch energies, ground-state magnetic order (`FM_out_of_plane` vs `FM_in_plane` vs `AFM_Neel_z` vs `NM`), and energy spreads in `per_material/*.json` and `funnel_master.csv`;
  - Torelli-Olsen Mermin-Wagner anisotropy-corrected 2D Curie temperature $T_C(J, \Delta, S)$ cleanly separating out-of-plane 2D ferromagnets (`CrI3`, `CrBr3`) from easy-plane (`CrGeTe3`, $\Delta=-0.37\text{ meV}$), antiferromagnetic (`MnPS3`, $J=-3.32\text{ meV}$), and non-magnetic (`MoS2`, `BN`) controls.

## Verified Benchmark Result (`benchmark_results/`)
- **Stage 1 Sentinels**: `calibration_passed = True`, **Recall = 1.00**, **Specificity = 1.00**, **Spearman $\rho = 1.00$**, `vsRef log10MAE = 0.057`.
- **Stage 3 QA (`G0–G5`)**: **ALL PASS**.
