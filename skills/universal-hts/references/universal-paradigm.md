# Universal 7-Stage High-Throughput Screening Paradigm

This manual codifies the invariant scientific and engineering skeleton shared by top-tier high-throughput computational materials studies (PRL / PRX / Nature Communications / npj Computational Materials).

## Stage-by-Stage Contract

| Stage | Goal | Invariant Output | Hard Gate / Sign-Off |
| :---: | :--- | :--- | :--- |
| **0** | Pool Hygiene | `pool/clean_pool.csv`, `pool/dropped.csv` | `spglib` primitive reduction, canonical `chemsys`, explicit exclusion log |
| **1** | Sentinel Calibration | `sentinel/sentinel_scoreboard.json` | 🛑 User confirms Recall, Specificity, proxy MAE/MaxErr, and HPC cost |
| **2** | Multi-Tier Funnel | `funnel/funnel_master.csv`, `per_material/*.json` | Resumable sharding, PMI-safe env, node-local `/tmp` auto-cleanup |
| **3** | Hard Technical QA | `qa/universal_qa_report.json` | Binary PASS/FAIL (`exit 1` on any unconverged, NaN, clash, or recipe gate violation) |
| **4** | Mechanism & Controls | `mechanism/` (positive/negative + polymorph pairs) | Quantitative decomposition + independent verification at extrema/boundaries |
| **5** | Leak-Free Descriptors | `descriptors/descriptor_audit_summary.json` | Strict ground-state provenance, Nested `chemsys` Group-CV, `ROC-AUC` & `PR-AUC` |
| **6** | Audit & Publication | `qa/audit_log.md`, `figures/{PNG_600dpi,PDF_vector,SVG_vector}` | Approximation sensitivity (`ISPIN/SOC/vdW/+U`), gray-zone check, triple-format figures |

## Cross-Domain Reviewer Defense Checklist

Before submitting any HTS manuscript produced with `universal-hts`, verify:
1. **Selection transparency**: Exact funnel attrition counts from initial pool to final curated set, with zero hidden manual exclusions.
2. **Proxy honesty**: Tier-1 MLIP/GNN/surrogate accuracy reported with both MAE and worst-case error, clearly positioned as pre-screening unless DFT-verified.
3. **Physical integrity**: Electronic/ionic convergence 100%, no atomic collisions, and structural phase preservation checked between initial and target conditions.
4. **Statistical hygiene**: No random K-fold leakage across polymorphs of the same chemical system (`chemsys`); imbalanced screening tasks report `PR-AUC (AP)` alongside `ROC-AUC`.
5. **Approximation boundaries**: Targeted sensitivity checks for magnetism (`ISPIN=2`), spin-orbit coupling (`SOC`), dispersion (`vdW`), or correlation (`+U`) where chemically relevant.
