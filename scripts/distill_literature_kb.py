#!/usr/bin/env python3
"""Distill knowledge_base/HTS_literature_800.sqlite into a compact YAML index
for fast Agent lookup inside skills/universal-hts/references/literature_knowledge_index.yaml.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SQLITE_PATH = REPO_ROOT / "knowledge_base" / "HTS_literature_800.sqlite"
OUT_YAML = REPO_ROOT / "skills" / "universal-hts" / "references" / "literature_knowledge_index.yaml"

DOMAIN_TO_RECIPES = {
    "D01": ["phase_stability_hull"],
    "D02": ["alloy_mechanics"],
    "D03": ["finite_temp_bandgap"],
    "D04": ["photovoltaic_bandgap"],
    "D05": ["thermoelectric_zt", "seko_2015_prl_kappa_l"],
    "D06": ["2d_magnetism", "torelli_2020_2d_magnetic_tc"],
    "D07": ["ferroelectric_polar", "smidt_2020_ferroelectric_pairs"],
    "D08": ["superconductor_topological"],
    "D09": ["solid_electrolyte", "kahle_2020_solid_electrolyte_md"],
    "D10": ["catalysis_adsorption", "norskov_2005_her_volcano"],
    "D11": [],
    "D12": [],
}


def main() -> None:
    if not SQLITE_PATH.exists():
        raise FileNotFoundError(f"Missing SQLite knowledge base: {SQLITE_PATH}")

    conn = sqlite3.connect(f"file:{SQLITE_PATH}?mode=ro", uri=True)
    cur = conn.cursor()

    total_papers = cur.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
    total_domains = cur.execute("SELECT COUNT(*) FROM domains").fetchone()[0]
    total_directions = cur.execute("SELECT COUNT(*) FROM directions").fetchone()[0]
    total_curated = cur.execute("SELECT COUNT(*) FROM paper_details").fetchone()[0]
    total_sentinels = cur.execute("SELECT COUNT(*) FROM sentinels").fetchone()[0]

    top_tools = []
    for name, ttype, npapers in cur.execute(
        """
        SELECT name, type, COUNT(DISTINCT doi) AS n_papers
        FROM extracted_tool_evidence
        GROUP BY name, type
        ORDER BY n_papers DESC, name ASC
        LIMIT 30
        """
    ):
        top_tools.append({"name": name, "type": ttype, "papers_mentioning": int(npapers)})

    domains_list = []
    for dom_id, name_zh in cur.execute(
        "SELECT domain_id, name_zh FROM domains ORDER BY domain_id"
    ).fetchall():
        paper_count = cur.execute(
            """
            SELECT COUNT(DISTINCT p.doi)
            FROM papers p
            JOIN directions dr ON dr.direction_id = p.direction_id
            WHERE dr.domain_id = ?
            """,
            (dom_id,),
        ).fetchone()[0]

        # Top tools in this domain
        dom_tools = [
            {"name": r[0], "type": r[1], "papers": int(r[2])}
            for r in cur.execute(
                """
                SELECT e.name, e.type, COUNT(DISTINCT e.doi) AS cnt
                FROM extracted_tool_evidence e
                JOIN papers p ON p.doi = e.doi
                JOIN directions dr ON dr.direction_id = p.direction_id
                WHERE dr.domain_id = ? AND e.type IN ('software', 'database', 'method')
                GROUP BY e.name, e.type
                ORDER BY cnt DESC, e.name ASC
                LIMIT 10
                """,
                (dom_id,),
            ).fetchall()
        ]

        # Curated workflows (3 per domain)
        curated = []
        for row in cur.execute(
            """
            SELECT p.doi, p.title, p.journal, p.year,
                   pd.study_type, pd.screening_workflow, pd.reported_results, pd.benchmark_summary
            FROM paper_details pd
            JOIN papers p ON p.doi = pd.doi
            JOIN directions dr ON dr.direction_id = p.direction_id
            WHERE dr.domain_id = ?
            ORDER BY p.year DESC, p.doi ASC
            """,
            (dom_id,),
        ).fetchall():
            doi = row[0]
            ptools = [
                r[0]
                for r in cur.execute(
                    "SELECT tool_name FROM paper_tools WHERE doi = ? ORDER BY tool_name", (doi,)
                ).fetchall()
            ]
            curated.append(
                {
                    "doi": doi,
                    "title": row[1],
                    "journal": row[2],
                    "year": int(row[3]) if str(row[3]).isdigit() else row[3],
                    "study_type": row[4],
                    "tools": ptools,
                    "screening_workflow": row[5],
                    "reported_results": row[6],
                    "benchmark_summary": row[7],
                }
            )

        # Sentinels in this domain
        sentinels = []
        for s in cur.execute(
            """
            SELECT s.sentinel_id, s.doi, s.material, s.structure, s.role,
                   s.observable, s.comparator, s.reference_value, s.unit, s.conditions
            FROM sentinels s
            JOIN papers p ON p.doi = s.doi
            JOIN directions dr ON dr.direction_id = p.direction_id
            WHERE dr.domain_id = ?
            ORDER BY s.sentinel_id
            """,
            (dom_id,),
        ).fetchall():
            entry = {
                "sentinel_id": s[0],
                "doi": s[1],
                "material": s[2],
                "structure": s[3],
                "role": s[4],
                "observable": s[5],
            }
            if s[7] is not None and str(s[7]).strip() != "":
                entry["comparator"] = s[6] or "="
                entry["reference_value"] = s[7]
                if s[8]:
                    entry["unit"] = s[8]
            if s[9]:
                entry["conditions"] = s[9]
            sentinels.append(entry)

        domains_list.append(
            {
                "domain_id": dom_id,
                "name_zh": name_zh,
                "paper_count": int(paper_count),
                "mapped_recipes": DOMAIN_TO_RECIPES.get(dom_id, []),
                "top_tools": dom_tools,
                "curated_workflows": curated,
                "sentinels": sentinels,
            }
        )

    conn.close()

    payload = {
        "schema_version": "1.0",
        "source_database": "knowledge_base/HTS_literature_800.sqlite",
        "coverage": {
            "total_papers": int(total_papers),
            "year_span": "2010-2025",
            "total_domains": int(total_domains),
            "total_directions": int(total_directions),
            "curated_workflows": int(total_curated),
            "curated_sentinels": int(total_sentinels),
        },
        "top_tools_across_800_papers": top_tools,
        "domains": domains_list,
    }

    OUT_YAML.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_YAML, "w", encoding="utf-8") as f:
        yaml.safe_dump(payload, f, allow_unicode=True, sort_keys=False, width=110)

    print(f"Wrote {OUT_YAML} ({OUT_YAML.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
