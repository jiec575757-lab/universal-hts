# HTS Literature Knowledge Base (2010–2025)

This directory stores the curated open-metadata knowledge base powering `universal-hts`'s domain recipes, tool recommendations, and golden sentinel benchmarks.

## Contents

| File | Description |
| :--- | :--- |
| `HTS_literature_800.sqlite` | Structured SQLite catalog of **800** peer-reviewed computational HTS papers (2010–2025) organized into **12 material domains** and **107 research directions**, including **36 curated end-to-end workflows**, **60 categorized tools**, **2,654 tool-usage excerpts**, and **62 reference sentinels**. |
| `HTS_toptier_2010-2025.json` / `.xlsx` | Exported top-tier HTS literature table in JSON and Excel formats for quick browsing or spreadsheet filtering. |
| `HTS_literature_mindmap.html` | Interactive standalone HTML mind map visualizing the 12 domains, 107 directions, and curated workflows (open directly in any browser). |
| `smidt2020_reference_cases.json` | Open benchmark metadata from Smidt *et al.*, *Sci. Data* 7, 72 (2020) (CC-BY / Figshare `10.6084/m9.figshare.6025634.v4`) documenting polar/nonpolar endpoint pairs and 10-point same-branch polarization paths. |

## Distilled Lightweight Agent Index

To keep the packaged Agent Skill (`skills/universal-hts/`) ultra-lightweight while retaining full domain guidance, run:

```bash
python3 scripts/distill_literature_kb.py
```

This distills `HTS_literature_800.sqlite` into a compact (~45 KB) YAML knowledge index at:
`skills/universal-hts/references/literature_knowledge_index.yaml`

Query it directly via CLI:
```bash
python3 skills/universal-hts/scripts/run_hts.py knowledge --domain D07
python3 skills/universal-hts/scripts/run_hts.py knowledge --query "ferroelectric"
```

## Licensing & Copyright Note

No copyrighted publisher PDFs are redistributed in this repository. All bibliographic entries contain factual metadata (DOIs, journal titles, publication years, domain tags, and structured workflow summaries) pointing to the original publisher / arXiv / open-data repositories.
