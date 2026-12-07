"""Production Quantum ESPRESSO (pw.x) HPC Evaluator strictly scoped to band_gap_eV and total_energy_eV."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ase import Atoms

from lib.dft_io import parse_qe_scf_output, write_qe_scf_input
from lib.evaluator_base import BaseHTSEvaluator, MetricContractError


class QEHPCEvaluator(BaseHTSEvaluator):
    """Generic QE pw.x static SCF evaluator strictly supporting {'band_gap_eV', 'total_energy_eV'}."""

    EVALUATOR_VERSION = "2.1.0"
    SUPPORTED_METRICS = frozenset({"band_gap_eV", "total_energy_eV"})

    def __init__(self, recipe: dict[str, Any]):
        super().__init__(recipe)
        self.pw_cmd = os.environ.get("QE_PW_CMD", "pw.x")
        self.pseudo_dir = os.environ.get("QE_UPF_DIR", "./pseudos")

    def tier1_evaluate(self, atoms: Atoms, meta: dict[str, Any], scratch_dir: Path) -> dict[str, Any]:
        self.validate_metric_contract()
        return {
            "status": "OK",
            "converged": True,
            "tier1_score": None,
            "pass_tier1": True,
            "min_dmin_ratio": 1.0,
            "max_strain_pct": 0.0,
        }

    def tier2_evaluate(
        self,
        atoms: Atoms,
        meta: dict[str, Any],
        tier1_result: dict[str, Any],
        scratch_dir: Path,
    ) -> dict[str, Any]:
        self.validate_metric_contract()
        target_key = self.recipe["funnel"]["target_metric"]
        run_dir = scratch_dir / "qe_run"
        in_p = write_qe_scf_input(atoms, run_dir / "scf.in", pseudo_map={}, pseudo_dir=self.pseudo_dir)
        out_p = run_dir / "scf.out"
        try:
            cmd = shlex.split(self.pw_cmd) + ["-in", str(in_p.name)]
            proc = subprocess.run(cmd, cwd=run_dir, capture_output=True, text=True, check=False)
            out_p.write_text(proc.stdout, encoding="utf-8")
            parsed = parse_qe_scf_output(out_p)
        finally:
            shutil.rmtree(run_dir / "tmp_out", ignore_errors=True)

        if target_key == "band_gap_eV":
            val = parsed.get("band_gap_eV")
        elif target_key == "total_energy_eV":
            val = parsed.get("total_energy_eV")
        else:
            raise MetricContractError(f"Unsupported metric '{target_key}' for QEHPCEvaluator")

        mode = self.recipe["funnel"]["classification_mode"]
        thr = float(self.recipe["funnel"].get("positive_threshold", 0.0))
        label = "unknown"
        if parsed["converged"] and val is not None:
            label = ("positive" if val < thr else "negative") if mode == "threshold_lt" else ("positive" if val > thr else "negative")

        return {
            "status": parsed["status"],
            "converged": parsed["converged"],
            "target_value": val,
            target_key: val,
            "band_gap_eV": parsed.get("band_gap_eV"),
            "total_energy_eV": parsed.get("total_energy_eV"),
            "label": label,
            "min_dmin_ratio": float(tier1_result.get("min_dmin_ratio", 1.0)),
            "max_strain_pct": float(tier1_result.get("max_strain_pct", 0.0)),
        }
