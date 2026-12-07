# Mode B SOP: Ingest Any HTS Paper or Existing Project into a Reusable Recipe

Use this procedure whenever the user provides a published high-throughput paper (PDF/Markdown) or an existing lab script directory and wants to convert it into a standardized, reusable recipe under `universal-hts`.

## 5-Step Extraction Checklist

1. **Map the Paper's Funnel to the 7 Stages**:
   - **Pool (Stage 0)**: Source database (MP/ICSD/OQMD/C2DB), composition rules (e.g., non-radioactive, exclude metals/alloys, max primitive atoms, crystal dimensionality).
   - **Sentinels (Stage 1)**: Extract 6–20 experimentally known positive and negative benchmark compounds cited in the paper's validation table/Fig. 1.
   - **Tier-1 & Tier-2 Calculators (Stage 2)**: Identify the fast surrogate/MLIP/symmetry filter (`Tier-1`) and the high-fidelity DFT/MD confirmation (`Tier-2`), along with their pass gates.
   - **Hard QA Gates (Stage 3)**: Identify physical bounds that MUST hold (convergence, non-negative stability, minimum bond distance, target metric range).
   - **Mechanism & Descriptor Targets (Stages 4–5)**: Note which decomposition channels (COHP, Wannier, phonon branches, migration barrier) and ground-state descriptors the paper uses.

2. **Generate `recipe.yaml` from `_template.yaml`**:
   - Populate every required section (`metadata`, `pool`, `sentinels`, `funnel`, `qa_gates`, `mechanism`, `descriptor`).
   - Validate immediately with `python3 <skill>/scripts/list_recipes.py --recipe <new_recipe.yaml>`.

3. **Wrap Existing Scripts into `BaseHTSEvaluator`**:
   - Run `python3 <skill>/scripts/ingest_recipe.py --recipe <new_recipe.yaml> --out-dir <slug>`.
   - Move only the domain-specific physics computation into `tier1_evaluate(self, atoms, meta)` and `tier2_evaluate(self, atoms, meta, tier1_result)`.
   - Strip all hardcoded paths, private cluster hostnames, and credentials; read them via `${ENV_VAR:-default}` from `config.yaml`.

4. **Lock Down Domain Bugs with `pytest`**:
   - Add 2–4 fast unit tests in `<slug>/test_evaluator.py` using tiny synthetic crystal fixtures (`Si`, `BaO`, etc.) verifying output keys, physical bounds, and hard-gate rejection.

5. **Run Dry-Run Sentinel Pilot**:
   - Execute `run_hts.py sentinel` on 3–6 sentinels to confirm the ingested workflow reproduces the paper's benchmark sign/magnitude before scaling up.
