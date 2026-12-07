# Offline Golden Sentinel Mini-DB (`references/golden_sentinels/`)

A compact portable benchmark registry containing **67 canonical crystal structures** (57 Materials Project CIFs + 10 Smidt 2020 *Sci. Data* polar/nonpolar endpoint pairs) and literature reference values spanning **10 built-in HTS domains**.

When you scaffold a campaign via `ingest_recipe.py --recipe <yaml> --out-dir <slug>`, the matching golden sentinel CIFs and `sentinel_pool.csv` (with `reference_value` ground truth) are automatically copied into `<slug>/sentinel/` — ready for offline Stage 1 calibration without hunting for benchmark CIFs.

| Domain Recipe (KB ID) | Suite CSV | Sentinels (+ / −) | Target Metric (Unit) | Canonical Materials |
| :--- | :--- | :---: | :--- | :--- |
| `phase_stability_hull` (`D01`) | [`phase_stability_hull.csv`](./phase_stability_hull.csv) | 6 (4 / 2) | `e_hull_meV_atom` (meV/atom) | `Zn3WN4`, `AlN`, `TiO2`, `MgO` vs `C (diamond)`, `ZrCoSb (meta)` |
| `alloy_mechanics` (`D02`) | [`alloy_mechanics.csv`](./alloy_mechanics.csv) | 5 (3 / 2) | `shear_modulus_GPa` (GPa) | `C (diamond)`, `WC`, `TiN` vs `Al`, `Cu` |
| `finite_temp_bandgap` (`D03`) | [`finite_temp_bandgap.csv`](./finite_temp_bandgap.csv) | 8 (5 / 3) | `dEg_100_500_meV` (meV) | `CuCl`, `PbS`, `PbSe`, `CsPbBr3`, `BaO` vs `Si`, `GaP`, `CdTe` |
| `photovoltaic_bandgap` (`D04`) | [`photovoltaic_bandgap.csv`](./photovoltaic_bandgap.csv) | 6 (4 / 2) | `direct_band_gap_eV` (eV) | `Rb2CuInCl6`, `Rb2AgInBr6`, `Cs2AgInBr6`, `GaAs` vs `MgO`, `Si` |
| `thermoelectric_zt` (`D05`) | [`thermoelectric_zt.csv`](./thermoelectric_zt.csv) | 7 (5 / 2) | `kappa_L_300K_WmK` (W/(m·K)) | `SnSe`, `AgCl`, `Bi2Te3`, `PbTe`, `PbSe` vs `MgO`, `Si` |
| `2d_magnetism` (`D06`) | [`2d_magnetism.csv`](./2d_magnetism.csv) | 4+ (FM/AFM/NM) | `curie_temp_K` (K) | `CrI3`, `CrBr3`, `CrGeTe3`, `MnPS3` vs `MoS2`, `BN` |
| `ferroelectric_polar` (`D07`) | [`ferroelectric_polar.csv`](./ferroelectric_polar.csv) | 5 + 10 paired CIFs | `spontaneous_polarization_uC_cm2` ($\mu\text{C/cm}^2$) | `BaTiO3`, `PbTiO3`, `LiNbO3`, `BiFeO3` (Smidt 2020 pairs), `KNbO3` vs `SrTiO3`, `MgO` |
| `superconductor_topological` (`D08`) | [`superconductor_topological.csv`](./superconductor_topological.csv) | 5 (3 / 2) | `superconducting_tc_K` (K) | `MgB2`, `LiMoN2`, `Nb3Sn` vs `Cu`, `MgO` |
| `solid_electrolyte` (`D09`) | [`solid_electrolyte.csv`](./solid_electrolyte.csv) | 4 + 5 Sendek CIFs | `migration_barrier_eV` (eV) | `Li3PS4`, `Li3InCl6`, `Li5B7S13`, `Li2B2S5`, `Li3ErCl6` vs `Li2O`, `LiF`, `LiCl`, `BaLiBS3` |
| `catalysis_adsorption` (`D10`) | [`catalysis_adsorption.csv`](./catalysis_adsorption.csv) | 4 (2 / 2) | `abs_delta_G_opt_eV` (eV) | `Pt`, `Pd` vs `Cu`, `Au` (bulk templates for slab generation) |

Machine-readable metadata & provenance for all 67 CIFs: [`registry.json`](./registry.json).
