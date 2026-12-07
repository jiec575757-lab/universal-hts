# Verified Literature Distillation Cases (Golden Sentinel Benchmarks)

Each entry under `references/literature_cases/` is an end-to-end Mode-B distilled literature case containing a validated `recipe.yaml`, a real GPU/CPU-runnable domain `evaluator.py`, portable Materials Project golden sentinel CIFs, experimental/DFT reference values, and verified benchmark results across **distinct physical morphologies** (3D anharmonic bulk phonons, 2D catalytic surfaces/slabs, and high-temperature solid-state ion dynamics MD).

| Case Directory | Morphology | Source Literature | Target Metric | Golden Sentinels | Verified Result |
| :--- | :--- | :--- | :--- | :---: | :--- |
| [`seko_2015_prl_kappa_l/`](./seko_2015_prl_kappa_l/README.md) | 3D Bulk Anharmonic Phonons | Seko *et al.*, *PRL* **115**, 205901 (2015) · Togo *et al.*, *PRB* **91**, 094306 (2015) | $\kappa_L(300\text{ K}) < 5.0$ W/(m·K) (`MatterSim + Phonopy Slack + Phono3py BTE`) | 10 MP crystals | Recall 1.00 · Spec 1.00 · `log10MAE=0.29` ($\rho=0.88$) · `G0–G6` PASS |
| [`norskov_2005_her_volcano/`](./norskov_2005_her_volcano/README.md) | Surface Slab + Adsorbate ZPE | Nørskov *et al.*, *JES* **152**, J23 (2005) · Greeley *et al.*, *Nature Mater.* **5**, 909 (2006) | $\|\Delta G_{\text{H}^*}\| < 0.28$ eV (`MatterSim fcc(111) + Multi-Site + Vib ZPE`) | 6 MP metals | Recall 1.00 · Spec 1.00 · `MAE=0.042 eV` ($\rho=1.00$) · `G0–G5, G7` PASS |
| [`kahle_2020_solid_electrolyte_md/`](./kahle_2020_solid_electrolyte_md/README.md) | High-T Ion Diffusion MD | Kahle *et al.*, *EES* **13**, 928 (2020) · Sendek *et al.*, *EES* **10**, 306 (2017) | $E_a < 0.50$ eV (`MatterSim Multi-T NVT-MD + MSD Arrhenius`) | 5 MP Li crystals | Recall 1.00 · Spec 1.00 · `MAE=0.122 eV` ($\rho=0.92$) · `G0–G5, G8` PASS |
