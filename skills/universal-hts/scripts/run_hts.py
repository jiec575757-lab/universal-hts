#!/usr/bin/env python3
"""Unified 7-Stage High-Throughput Screening CLI (Stages 0-3: pool, sentinel, funnel, qa)."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.evaluator_base import load_evaluator
from lib.funnel_runner import aggregate_funnel_master, run_sharded_funnel
from lib.pool_hygiene import clean_crystal_pool
from lib.recipe_loader import load_recipe
from lib.sentinel_bench import compute_sentinel_scoreboard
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
    enriched = []
    for r in run_res:
        enriched.append({
            **r,
            "expected_label": exp_map.get(r["material_id"], ""),
            "pred_label": r.get("label", ""),
        })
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Universal 7-Stage High-Throughput Screening CLI.")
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
    p_sent.add_argument("--evaluator", type=str, required=True, help="Path to evaluator.py or 'builtin_demo'.")
    p_sent.add_argument("--out-dir", type=Path, required=True)
    p_sent.add_argument("--project-pool-size", type=int, default=1000)
    p_sent.add_argument("--parallel-workers", type=int, default=16)
    p_sent.set_defaults(func=cmd_sentinel)

    p_fun = sub.add_parser("funnel", help="Stage 2: Sharded resumable multi-tier funnel execution.")
    p_fun.add_argument("--recipe", type=Path, required=True)
    p_fun.add_argument("--pool", type=Path, required=True)
    p_fun.add_argument("--evaluator", type=str, required=True, help="Path to evaluator.py or 'builtin_demo'.")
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

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
