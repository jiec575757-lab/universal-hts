# Verified Literature Distillation Cases (Golden Sentinel Benchmarks)

Each entry under `references/literature_cases/` is an end-to-end Mode-B distilled literature case containing a validated `recipe.yaml`, a real domain `evaluator.py`, portable Materials Project golden sentinel CIFs, experimental/DFT reference values, and empirical benchmark results used to stress-test and evolve the core `universal-hts` engine.

| Case Directory | Source Literature | Domain & Target Metric | Golden Sentinels | Verified Result |
| :--- | :--- | :--- | :---: | :--- |
| [`seko_2015_prl_kappa_l/`](./seko_2015_prl_kappa_l/README.md) | Seko *et al.*, *PRL* **115**, 205901 (2015) · Togo *et al.*, *PRB* **91**, 094306 (2015) | Thermoelectrics / $\kappa_L(300\text{ K}) < 5.0$ W/(m·K) (`MatterSim + Phonopy Slack + Phono3py BTE`) | 10 MP crystals (0.8–285 W/mK) | Recall 1.00 · Spec 1.00 · Proxy `log10MAE=0.29` ($\rho=0.88$) · QA `G0–G6` PASS |
