# `universal-hts` — Universal 7-Stage High-Throughput Materials Screening Engine

A domain-agnostic meta-skill that turns the battle-tested 7-stage high-throughput computational materials paradigm into a pluggable, recipe-driven engine.

## Why `universal-hts`?

Instead of rewriting boilerplate screening pipelines, Slurm sharders, sentinel scoreboards, and QA gatekeepers for every new materials property, define **one declarative `recipe.yaml`** + **one `BaseHTSEvaluator` plugin** and reuse the entire validated infrastructure across:

- Finite-temperature semiconductor band gaps (`finite_temp_bandgap.yaml`)
- Thermoelectrics (`thermoelectric_zt.yaml`)
- Solid-state electrolytes (`solid_electrolyte.yaml`)
- Ferroelectrics & polar switching (`ferroelectric_polar.yaml`)
- 2D magnetic materials (`2d_magnetism.yaml`)
- Heterogeneous catalysis (`catalysis_adsorption.yaml`)
- Or **any published HTS paper / existing lab project** via Mode B (`ingest-paper-to-recipe.md`)

## Quick Verification

```bash
sh skills/universal-hts/scripts/setup.sh
python3 skills/universal-hts/scripts/list_recipes.py
```

See [SKILL.md](./SKILL.md) for the complete workflow and CLI reference.
