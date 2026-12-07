# Built-In Domain Recipes Catalog

Select one of the 6 domain recipes below to drive `universal-hts`, or copy `_template.yaml` to ingest any new high-throughput paper/project.

| Recipe File | Domain | Tier-1 Fast Proxy | Tier-2 First-Principles | Primary Metric & Goal |
| :--- | :--- | :--- | :--- | :--- |
| [`finite_temp_bandgap.yaml`](./finite_temp_bandgap.yaml) | Finite-T Semiconductor Band Gaps | `MatterSim NPT+TDEP+A-SDM` + `Uni-HamGNN` | `VASP PAW (ICORELEVEL=1, LORBIT=11)` | $\Delta E_g(100\to 500\text{ K})$ (`anti` vs `normal`) |
| [`thermoelectric_zt.yaml`](./thermoelectric_zt.yaml) | Thermoelectrics (Low $\kappa_L$ / High $PF$) | `MLIP` anharmonic Grüneisen + BoltzTraP/Slack proxy | `VASP + Phono3py / ShengBTE` + BoltzTraP2 | Lattice $\kappa_L$ (W/mK) & peak $ZT$ |
| [`solid_electrolyte.yaml`](./solid_electrolyte.yaml) | Solid-State Electrolytes | `BVSE` + `MLIP` NVT-MD diffusivity (`Li/Na/Mg`) | `VASP AIMD / CI-NEB` + electrochemical window | Migration barrier $E_a$ (eV) & $\sigma_{300\text{ K}}$ |
| [`ferroelectric_polar.yaml`](./ferroelectric_polar.yaml) | Ferroelectrics & Polar Switching | Polar point-group filter + `MLIP` double-well barrier | `VASP Berry Phase (LCALCPOL)` + NEB | Spontaneous polarization $P_s$ ($\mu\text{C/cm}^2$) & $E_{\text{sw}}$ |
| [`2d_magnetism.yaml`](./2d_magnetism.yaml) | 2D Magnetic Materials | Exfoliation energy + `ISPIN=2` FM/AFM spin splitting | `VASP +U + SOC` MAE & Heisenberg $J_1, J_2$ MC | Magnetic anisotropy $E_{\text{MAE}}$ & $T_C$ (K) |
| [`catalysis_adsorption.yaml`](./catalysis_adsorption.yaml) | Heterogeneous Catalysis (HER/OER/CO2RR) | `MLIP` (e.g., OCP/EquiformerV2) slab relaxation | `VASP (ISPIN, vdW-D3)` adsorption $\Delta G_*$ | Optimal binding energy $|\Delta G_{\text{ads}} - \Delta G_{\text{opt}}|$ |
| [`_template.yaml`](./_template.yaml) | Custom / Ingested Paper | User-defined | User-defined | Any user-specified target metric |
