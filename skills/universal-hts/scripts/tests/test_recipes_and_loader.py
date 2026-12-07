"""Schema validation tests covering all 6 built-in domain recipes plus _template.yaml."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.recipe_loader import load_recipe, validate_recipe_dict


def test_all_builtin_recipes_pass_strict_schema():
    yamls = sorted(RECIPES_DIR.glob("*.yaml"))
    # _template.yaml + 6 domain recipes = 7 YAML files
    assert len(yamls) >= 7
    names = set()
    for yp in yamls:
        rec = load_recipe(yp)
        names.add(rec["metadata"]["name"])
    assert "finite_temp_bandgap" in names
    assert "thermoelectric_zt" in names
    assert "solid_electrolyte" in names
    assert "ferroelectric_polar" in names
    assert "2d_magnetism" in names
    assert "catalysis_adsorption" in names


def test_invalid_recipe_rejected_with_errors():
    errs = validate_recipe_dict({"metadata": {"name": "broken"}})
    assert len(errs) >= 2
    with pytest.raises(FileNotFoundError):
        load_recipe(RECIPES_DIR / "does_not_exist.yaml")
