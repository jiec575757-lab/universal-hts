"""Fast CLI lookup over the distilled 800-paper HTS literature knowledge index."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

INDEX_PATH = Path(__file__).resolve().parents[2] / "references" / "literature_knowledge_index.yaml"


def load_knowledge_index(path: Path | None = None) -> dict[str, Any]:
    p = path or INDEX_PATH
    if not p.exists():
        raise FileNotFoundError(f"Literature knowledge index not found: {p}")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def query_knowledge(
    *,
    domain: str | None = None,
    query: str | None = None,
    tool: str | None = None,
    index_path: Path | None = None,
) -> dict[str, Any]:
    kb = load_knowledge_index(index_path)
    domains = kb.get("domains", [])
    matched_domains = []

    dom_filter = domain.strip().upper() if domain else None
    q_low = query.strip().lower() if query else None
    t_low = tool.strip().lower() if tool else None

    for d in domains:
        if dom_filter and d["domain_id"].upper() != dom_filter:
            continue
        blob = " ".join(
            [
                d.get("domain_id", ""),
                d.get("name_zh", ""),
                " ".join(d.get("mapped_recipes", [])),
                " ".join(x.get("name", "") for x in d.get("top_tools", [])),
                " ".join(
                    f"{w.get('title', '')} {w.get('study_type', '')} {w.get('screening_workflow', '')} {' '.join(w.get('tools', []))}"
                    for w in d.get("curated_workflows", [])
                ),
                " ".join(
                    f"{s.get('material', '')} {s.get('observable', '')}"
                    for s in d.get("sentinels", [])
                ),
            ]
        ).lower()
        if q_low and q_low not in blob:
            continue
        if t_low:
            tool_names = [x.get("name", "").lower() for x in d.get("top_tools", [])]
            wf_tools = [t.lower() for w in d.get("curated_workflows", []) for t in w.get("tools", [])]
            if not any(t_low in x for x in tool_names + wf_tools):
                continue
        matched_domains.append(d)

    return {
        "coverage": kb.get("coverage", {}),
        "matched_domain_count": len(matched_domains),
        "domains": matched_domains,
        "top_tools_global": kb.get("top_tools_across_800_papers", [])[:15],
    }


def format_knowledge_summary(res: dict[str, Any]) -> str:
    cov = res.get("coverage", {})
    lines = [
        f"HTS Literature Knowledge Index ({cov.get('total_papers', 0)} papers, {cov.get('year_span', '')}, "
        f"{cov.get('total_domains', 0)} domains, {cov.get('curated_workflows', 0)} curated workflows, "
        f"{cov.get('curated_sentinels', 0)} sentinels)",
        "-" * 78,
    ]
    for d in res.get("domains", []):
        recipes = ", ".join(d.get("mapped_recipes") or ["(Mode B candidate)"])
        tools = ", ".join(f"{t['name']}({t['papers']})" for t in d.get("top_tools", [])[:6])
        lines.append(f"[{d['domain_id']}] {d['name_zh']} ({d['paper_count']} papers) -> recipes: {recipes}")
        lines.append(f"  Top tools : {tools}")
        for wf in d.get("curated_workflows", []):
            lines.append(f"  * ({wf['year']}, {wf['journal']}) {wf['study_type']} | DOI: {wf['doi']}")
            lines.append(f"    Workflow: {wf['screening_workflow']}")
        num_sents = [s for s in d.get("sentinels", []) if "reference_value" in s]
        if num_sents:
            s_str = "; ".join(
                f"{s['material']} ({s['observable']} {s.get('comparator', '=')} {s['reference_value']} {s.get('unit', '')})".strip()
                for s in num_sents[:5]
            )
            lines.append(f"  Sentinels : {s_str}")
    return "\n".join(lines)
