# Built-In Domain Recipes Catalog (10 Domains)

Select one of the **10 domain recipes** below to drive `universal-hts` (backed by the 12-domain / 800-paper `literature_knowledge_index.yaml`), or copy `_template.yaml` to ingest any new high-throughput paper/project.

| Recipe File | Domain (KB ID) | Tier-1 Fast Proxy | Tier-2 First-Principles | Primary Metric & Goal |
| :--- | :--- | :--- | :--- | :--- |
| [`phase_stability_hull.yaml`](./phase_stability_hull.yaml) | Crystal Phase Stability & Convex Hull (`D01`) | `MatterSim` relaxation + convex hull (`pymatgen`) | `VASP PBE/r2SCAN` convex hull `E_hull` | $E_{\text{hull}} < 50$ meV/atom |
| [`alloy_mechanics.yaml`](./alloy_mechanics.yaml) | Alloys, Hard Materials & Mechanics (`D02`) | `MLIP` finite-strain $C_{ij}$ + Born stability | `VASP IBRION=6` elastic tensor | Shear modulus $G_{\text{VRH}} > 120$ GPa |
| [`finite_temp_bandgap.yaml`](./finite_temp_bandgap.yaml) | Finite-T Semiconductor Band Gaps (`D03`) | `MatterSim NPT+TDEP+A-SDM` + `Uni-HamGNN` | `VASP PAW (ICORELEVEL=1, LORBIT=11)` | $\Delta E_g(100\to 500\text{ K})$ (`anti` vs `normal`) |
| [`photovoltaic_bandgap.yaml`](./photovoltaic_bandgap.yaml) | Photovoltaic & Optoelectronic Absorbers (`D04`) | `PBE` gap + direct/indirect & parity screen | `VASP HSE06+SOC` & SLME | Direct gap $E_g \in [1.0, 1.8]$ eV |
| [`thermoelectric_zt.yaml`](./thermoelectric_zt.yaml) | Thermoelectrics — Low $\kappa_L$ / High $ZT$ (`D05`) | `MLIP` anharmonic Grüneisen + Phonopy Slack | `VASP + Phono3py / ShengBTE` + BoltzTraP2 | Lattice $\kappa_L$ (W/mK) & peak $ZT$ |
| [`2d_magnetism.yaml`](./2d_magnetism.yaml) | 2D Magnetic Monolayers (`D06`) | 2D exfoliation + multi-config `FM/AFM` splitting | `GPAW/VASP +U + SOC` MAE & Heisenberg $J$ | Spin-wave gap $\Delta > 0$ & $T_C$ (K) |
| [`ferroelectric_polar.yaml`](./ferroelectric_polar.yaml) | Ferroelectrics & Polar Switching (`D07`) | Paired nonpolar/polar `MLIP` well + Born $Z^*$ | `VASP Berry Phase (LCALCPOL)` + NEB (`G9`) | Spontaneous polarization $P_s$ ($\mu\text{C/cm}^2$) |
| [`superconductor_topological.yaml`](./superconductor_topological.yaml) | Conventional Superconductors (`D08`) | $N(E_F)$ + `MLIP` Debye $\omega_D$ + phonon check | `QE DFPT` Eliashberg / Allen-Dynes $T_C$ | Superconducting $T_C > 10$ K |
| [`solid_electrolyte.yaml`](./solid_electrolyte.yaml) | Solid-State Electrolytes (`D09`) | `BVSE` + `MLIP` multi-T NVT-MD (`G8` host RMSD) | `VASP AIMD / CI-NEB` + electrochemical window | Migration barrier $E_a$ (eV) & $\sigma_{300\text{ K}}$ |
| [`catalysis_adsorption.yaml`](./catalysis_adsorption.yaml) | Heterogeneous Catalysis — HER/OER (`D10`) | `MLIP` slab + adsorbate + vib ZPE (`G7`) | `VASP (ISPIN, vdW-D3)` adsorption $\Delta G_*$ | Optimal binding $|\Delta G_{\text{H}^*}| < 0.28$ eV |
| [`_template.yaml`](./_template.yaml) | Custom / Ingested Paper (`D11/D12/...`) | User-defined | User-defined | Any user-specified target metric |
