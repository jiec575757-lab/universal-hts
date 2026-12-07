#!/usr/bin/env python3
"""Unified 7-Stage High-Throughput Screening CLI (pool, sentinel, funnel, qa, report, submit, dashboard)."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dashboard import export_static_html, make_handler
from lib.audit_report import build_scientific_audit
from lib.evaluator_base import load_evaluator
from lib.funnel_runner import aggregate_funnel_master, run_sharded_funnel
from lib.pool_hygiene import clean_crystal_pool
from lib.recipe_loader import load_recipe
from lib.sentinel_bench import compute_sentinel_scoreboard
from lib.slurm_ops import render_slurm_array_script, summarize_checkpoint_progress
from lib.universal_qa import evaluate_universal_qa


def cmd_pool(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    stats = clean_crystal_pool(args.input_dir, recipe, args.out, dropped_csv=args.dropped_out)
    print(f"[run_hts:pool] scanned={stats['scanned']} kept={stats['kept']} dropped={stats['dropped']} -> {args.out}")
    return 0


def cmd_sentinel(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    evaluator = load_evaluator(args.evaluator, recipe)
    rows = list(csv.DictReader(args.sentinel_csv.open(encoding="utf-8")))
    run_res = run_sharded_funnel(
        rows=rows,
        evaluator=evaluator,
        recipe=recipe,
        out_dir=args.out_dir,
        shard_id=1,
        num_shards=1,
        force_tier2=True,
    )
    exp_map = {r["material_id"]: r.get("expected_label", "") for r in rows}
    enriched = [
        {**r, "expected_label": exp_map.get(r["material_id"], ""), "pred_label": r.get("label", "")}
        for r in run_res
    ]
    scoreboard = compute_sentinel_scoreboard(
        enriched,
        recipe=recipe,
        total_pool_size=args.project_pool_size,
        parallel_workers=args.parallel_workers,
    )
    sb_path = args.out_dir / "sentinel_scoreboard.json"
    sb_path.write_text(json.dumps(scoreboard, indent=2) + "\n", encoding="utf-8")
    aggregate_funnel_master(args.out_dir, args.out_dir / "sentinel_master.csv")
    print(
        f"[run_hts:sentinel] passed={scoreboard['calibration_passed']} | "
        f"Recall={scoreboard['recall']} Spec={scoreboard['specificity']} "
        f"MAE={scoreboard['proxy_vs_dft_mae']} | est_wall={scoreboard['projected_walltime_hours']}h -> {sb_path}"
    )
    return 0 if scoreboard["calibration_passed"] else 1


def cmd_funnel(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    evaluator = load_evaluator(args.evaluator, recipe)
    rows = list(csv.DictReader(args.pool.open(encoding="utf-8")))
    res = run_sharded_funnel(
        rows=rows,
        evaluator=evaluator,
        recipe=recipe,
        out_dir=args.out_dir,
        shard_id=args.shard_id,
        num_shards=args.num_shards,
        force_tier2=args.force_tier2,
    )
    n_master = aggregate_funnel_master(args.out_dir, args.out_dir / "funnel_master.csv")
    ok_cnt = sum(1 for r in res if r.get("status") == "OK")
    print(f"[run_hts:funnel] shard {args.shard_id}/{args.num_shards}: OK={ok_cnt}/{len(res)} | master_rows={n_master}")
    return 0


def cmd_qa(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    rows = list(csv.DictReader(args.results_csv.open(encoding="utf-8")))
    if not rows:
        print("FAIL: empty results CSV", file=sys.stderr)
        return 1
    report = evaluate_universal_qa(rows, recipe)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    rep_path = args.out_dir / "universal_qa_report.json"
    rep_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[run_hts:qa] Overall: {report['overall']} (N={report['n_materials']}) -> {rep_path}")
    for g, info in report["gates"].items():
        print(f"  - {g:18s}: {info['status']} (failed={info['n_failed']})")
    return 0 if report["overall"] == "PASS" else 1


def cmd_report(args: argparse.Namespace) -> int:
    pdir = args.project.resolve()
    recipe = load_recipe(args.recipe or (pdir / "recipe.yaml"))
    results_csv = args.results_csv or (pdir / "funnel" / "funnel_master.csv")
    rows = list(csv.DictReader(results_csv.open(encoding="utf-8")))

    qa_p = pdir / "qa" / "universal_qa_report.json"
    qa_rep = json.loads(qa_p.read_text(encoding="utf-8")) if qa_p.is_file() else None
    sb_p = pdir / "sentinel" / "sentinel_scoreboard.json"
    sb_rep = json.loads(sb_p.read_text(encoding="utf-8")) if sb_p.is_file() else None

    audit_data, audit_md = build_scientific_audit(rows, recipe, qa_report=qa_rep, sentinel_scoreboard=sb_rep)
    out_dir = pdir / "qa"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_p = out_dir / "audit_summary.json"
    md_p = out_dir / "audit_log.md"
    json_p.write_text(json.dumps(audit_data, indent=2) + "\n", encoding="utf-8")
    md_p.write_text(audit_md, encoding="utf-8")

    if args.export_dashboard:
        html_p = export_static_html(pdir, out_dir / "dashboard.html")
        print(f"[run_hts:report] Exported offline dashboard -> {html_p}")

    print(
        f"[run_hts:report] N={audit_data['n_total']} | chemsys={audit_data['n_unique_chemsys']} | "
        f"polymorph_switches={len(audit_data['polymorph_switches'])} | gray_zone={audit_data['gray_zone_count']} -> {md_p}"
    )
    return 0


def cmd_submit(args: argparse.Namespace) -> int:
    pdir = args.project.resolve()
    script_txt = render_slurm_array_script(
        project_dir=pdir,
        skill_scripts_dir=Path(__file__).resolve().parent,
        evaluator_spec=args.evaluator,
        job_name=args.job_name,
        partition=args.partition,
        num_shards=args.num_shards,
        cores_per_node=args.cores_per_node,
        walltime=args.walltime,
        force_tier2=args.force_tier2,
    )
    out_p = args.out or (pdir / "submit_funnel.slurm")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(script_txt, encoding="utf-8")
    out_p.chmod(0o755)

    clean_csv = pdir / "pool" / "clean_pool.csv"
    pool_n = sum(1 for _ in csv.DictReader(clean_csv.open(encoding="utf-8"))) if clean_csv.is_file() else 0
    prog = summarize_checkpoint_progress(pool_n, pdir / "funnel")
    print(f"[run_hts:submit] Wrote Slurm array script -> {out_p}")
    print(f"  - Resume progress: {prog['completed']}/{prog['pool_size']} ({prog['pct_complete']}%) | Submit via: sbatch {out_p}")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    if args.export_html is not None:
        out_p = export_static_html(args.project, args.export_html)
        print(f"[run_hts:dashboard] Exported standalone HTML -> {out_p}")
        return 0
    from http.server import HTTPServer

    server = HTTPServer((args.host, args.port), make_handler(args.project))
    print(f"[run_hts:dashboard] Live dashboard at http://{args.host}:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Universal 7-Stage High-Throughput Screening CLI (v2.0).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pool = sub.add_parser("pool", help="Stage 0: Clean and standardize CIF/POSCAR crystal pool.")
    p_pool.add_argument("--recipe", type=Path, required=True)
    p_pool.add_argument("--input-dir", type=Path, required=True)
    p_pool.add_argument("--out", type=Path, required=True)
    p_pool.add_argument("--dropped-out", type=Path, default=None)
    p_pool.set_defaults(func=cmd_pool)

    p_sent = sub.add_parser("sentinel", help="Stage 1: Sentinel calibration and walltime projection.")
    p_sent.add_argument("--recipe", type=Path, required=True)
    p_sent.add_argument("--sentinel-csv", type=Path, required=True)
    p_sent.add_argument("--evaluator", type=str, required=True, help="Plugin name (builtin_demo|ase_mlip|vasp_hpc|qe_hpc) or .py path.")
    p_sent.add_argument("--out-dir", type=Path, required=True)
    p_sent.add_argument("--project-pool-size", type=int, default=1000)
    p_sent.add_argument("--parallel-workers", type=int, default=16)
    p_sent.set_defaults(func=cmd_sentinel)

    p_fun = sub.add_parser("funnel", help="Stage 2: Sharded resumable multi-tier funnel execution.")
    p_fun.add_argument("--recipe", type=Path, required=True)
    p_fun.add_argument("--pool", type=Path, required=True)
    p_fun.add_argument("--evaluator", type=str, required=True, help="Plugin name (builtin_demo|ase_mlip|vasp_hpc|qe_hpc) or .py path.")
    p_fun.add_argument("--out-dir", type=Path, required=True)
    p_fun.add_argument("--shard-id", type=int, default=1)
    p_fun.add_argument("--num-shards", type=int, default=1)
    p_fun.add_argument("--force-tier2", action="store_true")
    p_fun.set_defaults(func=cmd_funnel)

    p_qa = sub.add_parser("qa", help="Stage 3: Universal hard technical QA gatekeeper (exits 1 on FAIL).")
    p_qa.add_argument("--recipe", type=Path, required=True)
    p_qa.add_argument("--results-csv", type=Path, required=True)
    p_qa.add_argument("--out-dir", type=Path, required=True)
    p_qa.set_defaults(func=cmd_qa)

    p_rep = sub.add_parser("report", help="Stages 4-6: Polymorph switch discovery & reviewer audit_log.md.")
    p_rep.add_argument("--project", type=Path, required=True)
    p_rep.add_argument("--recipe", type=Path, default=None)
    p_rep.add_argument("--results-csv", type=Path, default=None)
    p_rep.add_argument("--export-dashboard", action="store_true", help="Also write offline qa/dashboard.html.")
    p_rep.set_defaults(func=cmd_report)

    p_sub = sub.add_parser("submit", help="Generate Slurm array script with /tmp isolation and checkpoint resume.")
    p_sub.add_argument("--project", type=Path, required=True)
    p_sub.add_argument("--evaluator", type=str, default="evaluator.py")
    p_sub.add_argument("--job-name", type=str, default="uhts_funnel")
    p_sub.add_argument("--partition", type=str, default="normal")
    p_sub.add_argument("--num-shards", type=int, default=16)
    p_sub.add_argument("--cores-per-node", type=int, default=36)
    p_sub.add_argument("--walltime", type=str, default="24:00:00")
    p_sub.add_argument("--force-tier2", action="store_true")
    p_sub.add_argument("--out", type=Path, default=None)
    p_sub.set_defaults(func=cmd_submit)

    p_dash = sub.add_parser("dashboard", help="Launch live local Web Dashboard or export offline HTML.")
    p_dash.add_argument("--project", type=Path, required=True)
    p_dash.add_argument("--export-html", type=Path, default=None)
    p_dash.add_argument("--host", type=str, default="127.0.0.1")
    p_dash.add_argument("--port", type=int, default=8765)
    p_dash.set_defaults(func=cmd_dashboard)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
