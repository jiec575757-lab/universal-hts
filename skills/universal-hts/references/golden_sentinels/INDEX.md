# Offline Golden Sentinel Mini-DB (`references/golden_sentinels/`)

A lightweight (~40 KB) portable benchmark registry containing **29 canonical Materials Project crystal structures** and literature reference values spanning all **6 built-in HTS domains**.

When you scaffold a campaign via `ingest_recipe.py --recipe <yaml> --out-dir <slug>`, the matching golden sentinel CIFs and `sentinel_pool.csv` (with `reference_value` ground truth) are automatically copied into `<slug>/sentinel/` — ready for offline Stage 1 calibration without hunting for benchmark CIFs.

| Domain Recipe | Suite CSV | Sentinels (+ / −) | Target Metric (Unit) | Canonical Materials |
| :--- | :--- | :---: | :--- | :--- |
| `finite_temp_bandgap` | [`finite_temp_bandgap.csv`](./finite_temp_bandgap.csv) | 8 (5 / 3) | `dEg_100_500_meV` (meV) | `CuCl`, `PbS`, `PbSe`, `CsPbBr3`, `BaO` vs `Si`, `GaP`, `CdTe` |
| `thermoelectric_zt` | [`thermoelectric_zt.csv`](./thermoelectric_zt.csv) | 7 (5 / 2) | `kappa_L_300K_WmK` (W/(m·K)) | `SnSe`, `AgCl`, `Bi2Te3`, `PbTe`, `PbSe` vs `MgO`, `Si` |
| `solid_electrolyte` | [`solid_electrolyte.csv`](./solid_electrolyte.csv) | 4 (2 / 2) | `migration_barrier_eV` (eV) | `Li3PS4`, `Li3InCl6` vs `Li2O`, `LiF` |
| `ferroelectric_polar` | [`ferroelectric_polar.csv`](./ferroelectric_polar.csv) | 5 (3 / 2) | `spontaneous_polarization_uC_cm2` ($\mu\text{C/cm}^2$) | `BaTiO3`, `PbTiO3`, `KNbO3` vs `SrTiO3`, `MgO` |
| `2d_magnetism` | [`2d_magnetism.csv`](./2d_magnetism.csv) | 4 (3 / 1) | `curie_temp_K` (K) | `CrI3`, `CrBr3`, `CrGeTe3` vs `MoS2` |
| `catalysis_adsorption` | [`catalysis_adsorption.csv`](./catalysis_adsorption.csv) | 4 (2 / 2) | `abs_delta_G_opt_eV` (eV) | `Pt`, `Pd` vs `Cu`, `Au` (bulk templates for slab generation) |

Machine-readable metadata & MP provenance: [`registry.json`](./registry.json).
