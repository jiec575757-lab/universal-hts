"""Regression tests for recipe-driven 3-tier dependency probing & safe environment bootstrapping."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
RECIPES_DIR = SCRIPTS_DIR.parent / "references" / "recipes"
CHECK_ENV = SCRIPTS_DIR / "check_env.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.env_bootstrap import (
    install_tier1_python,
    install_tier2_tools,
    probe_environment,
    probe_tier3_tool,
    render_tier3_env_template,
)
from lib.recipe_loader import load_recipe, validate_recipe_dict


def test_all_builtin_recipes_declare_valid_3tier_dependencies():
    yamls = sorted(RECIPES_DIR.glob("*.yaml"))
    assert len(yamls) >= 7
    for yp in yamls:
        rec = load_recipe(yp)
        deps = rec["dependencies"]
        assert isinstance(deps["tier1_python_core"], list) and len(deps["tier1_python_core"]) >= 4
        assert isinstance(deps["tier1_python_domain"], list)
        assert isinstance(deps["tier2_mlip_and_open_tools"], list)
        assert isinstance(deps["tier3_external_licensed_or_hpc"], list)


def test_recipe_loader_rejects_missing_dependencies_section():
    rec = load_recipe(RECIPES_DIR / "thermoelectric_zt.yaml")
    del rec["dependencies"]
    errs = validate_recipe_dict(rec, source="broken.yaml")
    assert any("dependencies" in e for e in errs)


def test_probe_environment_classifies_three_tiers_accurately(monkeypatch):
    rec = load_recipe(RECIPES_DIR / "thermoelectric_zt.yaml")
    # Inject a guaranteed-missing synthetic package in each tier so the test is deterministic
    # regardless of which domain packages happen to be installed on the host.
    rec["dependencies"]["tier1_python_domain"] = ["definitely_not_installed_uhts_pkg_xyz"]
    rec["dependencies"]["tier2_mlip_and_open_tools"] = [
        {
            "name": "heavy-mlip-xyz",
            "pip": "heavy-mlip-xyz",
            "import_name": "heavy_mlip_xyz",
            "approx_size": "~420 MB",
            "notes": "Synthetic heavy MLIP",
        }
    ]
    monkeypatch.delenv("VASP_CMD", raising=False)
    monkeypatch.delenv("VASP_POTCAR_ROOT", raising=False)

    report = probe_environment(rec)
    assert report["core_ready"] is True
    assert report["recipe_name"] == "thermoelectric_zt"
    assert any(x["name"] == "definitely_not_installed_uhts_pkg_xyz" for x in report["auto_installable_tier1"])
    assert any(x["name"] == "heavy-mlip-xyz" for x in report["confirm_install_tier2"])
    assert any(x["name"] == "vasp_std" for x in report["manual_config_tier3"])


def test_tier3_requires_potcar_root_even_if_binary_found(monkeypatch):
    monkeypatch.setattr("lib.env_bootstrap.shutil.which", lambda b: "/usr/local/bin/vasp_std")
    monkeypatch.setenv("VASP_CMD", "mpirun -np 16 vasp_std")
    monkeypatch.delenv("VASP_POTCAR_ROOT", raising=False)

    res_missing_potcar = probe_tier3_tool(
        {"name": "vasp_std", "binary": "vasp_std", "env_vars": ["VASP_CMD", "VASP_POTCAR_ROOT"]}
    )
    assert res_missing_potcar["ready"] is False
    assert "VASP_POTCAR_ROOT" in res_missing_potcar["missing_env_vars"]

    monkeypatch.setenv("VASP_POTCAR_ROOT", "/opt/vasp/potpaw_PBE")
    res_ready = probe_tier3_tool(
        {"name": "vasp_std", "binary": "vasp_std", "env_vars": ["VASP_CMD", "VASP_POTCAR_ROOT"]}
    )
    assert res_ready["ready"] is True


def test_tier1_install_dry_run_plans_isolated_venv_without_executing(tmp_path):
    venv_dir = tmp_path / "campaign_venv"
    plan = install_tier1_python(["phono3py", "BoltzTraP2"], venv_dir=venv_dir, dry_run=True)
    assert plan["executed"] is False
    assert plan["dry_run"] is True
    assert not venv_dir.exists()
    assert len(plan["commands"]) == 2
    assert "-m" in plan["commands"][0] and "venv" in plan["commands"][0]
    assert "phono3py" in plan["commands"][1] and "BoltzTraP2" in plan["commands"][1]


def test_tier2_install_refuses_without_explicit_confirmation(tmp_path):
    items = [{"name": "mattersim", "pip": "mattersim", "approx_size": "~350 MB"}]
    with pytest.raises(PermissionError, match="--confirm-heavy"):
        install_tier2_tools(items, venv_dir=tmp_path / ".venv", confirmed=False, dry_run=True)

    # With explicit confirmation + dry_run, returns planned command safely
    plan = install_tier2_tools(
        items + [{"name": "uni-hamgnn", "pip": "", "approx_size": "~950 MB", "notes": "Manual git repo"}],
        venv_dir=tmp_path / ".venv",
        confirmed=True,
        dry_run=True,
    )
    assert plan["confirmed"] is True
    assert plan["dry_run"] is True
    assert "mattersim" in plan["packages"]
    assert len(plan["manual_source_tools"]) == 1
    assert plan["manual_source_tools"][0]["name"] == "uni-hamgnn"


def test_cli_check_env_json_dry_run_safety_gate_and_env_template(tmp_path):
    recipe_path = RECIPES_DIR / "thermoelectric_zt.yaml"
    env_tpl_path = tmp_path / "hpc_env.sh"

    # 1) JSON probe + write Tier-3 template
    proc = subprocess.run(
        [
            sys.executable,
            str(CHECK_ENV),
            "--recipe",
            str(recipe_path),
            "--json",
            "--write-env-template",
            str(env_tpl_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["recipe_name"] == "thermoelectric_zt"
    assert data["core_ready"] is True
    assert env_tpl_path.is_file()
    tpl_text = env_tpl_path.read_text(encoding="utf-8")
    assert "VASP_CMD" in tpl_text and "VASP_POTCAR_ROOT" in tpl_text

    # 2) Tier-2 install WITHOUT --confirm-heavy MUST exit 1 (hard safety block)
    blocked = subprocess.run(
        [
            sys.executable,
            str(CHECK_ENV),
            "--recipe",
            str(recipe_path),
            "--install-tier2",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert blocked.returncode == 1
    assert "--confirm-heavy" in (blocked.stderr + blocked.stdout)

    # 3) Tier-2 install WITH --confirm-heavy --dry-run exits 0
    allowed = subprocess.run(
        [
            sys.executable,
            str(CHECK_ENV),
            "--recipe",
            str(recipe_path),
            "--install-tier2",
            "--confirm-heavy",
            "--venv",
            str(tmp_path / ".venv"),
            "--dry-run",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert allowed.returncode == 0, allowed.stderr
    allowed_data = json.loads(allowed.stdout)
    assert allowed_data["actions"]["tier2_install"]["confirmed"] is True


def test_render_tier3_env_template_handles_empty_missing_list():
    txt = render_tier3_env_template([], recipe_name="demo")
    assert "No missing Tier-3" in txt
