#!/usr/bin/env python3
"""Unified 7-Stage High-Throughput Screening CLI (pool, sentinel, funnel, merge, qa, report, submit, dashboard)."""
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


def _is_ref_row(r: dict) -> bool:
    return str(r.get("is_reference", "")).strip().lower() in {"true", "1", "yes"}


def cmd_pool(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    stats = clean_crystal_pool(
        args.input_dir,
        recipe,
        args.out,
        dropped_csv=args.dropped_out,
        references_csv=getattr(args, "references_csv", None),
    )
    print(
        f"[run_hts:pool] scanned={stats['scanned']} kept={stats['kept']} "
        f"dropped={stats['dropped']} references={stats.get('references', 0)} -> {args.out}"
    )
    return 0


def cmd_tools(args: argparse.Namespace) -> int:
    from lib.env_bootstrap import discover_local_screening_tools, format_local_tools_inventory

    pdir = args.project.resolve() if args.project else None
    recipe = None
    if args.recipe:
        recipe = load_recipe(args.recipe)
    elif pdir and (pdir / "recipe.yaml").is_file():
        recipe = load_recipe(pdir / "recipe.yaml")

    scan_dirs = list(args.scan_dir or [])
    if pdir and pdir not in scan_dirs:
        scan_dirs.append(pdir)

    inv = discover_local_screening_tools(extra_dirs=scan_dirs, recipe=recipe)
    out_p = args.out or (pdir / "local_tools_inventory.json" if pdir else None)
    if out_p is not None:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(inv, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(inv, indent=2, ensure_ascii=False))
    else:
        print(format_local_tools_inventory(inv))
        if out_p is not None:
            print(f"\n[run_hts:tools] Saved local tools & trained-model inventory -> {out_p}")
    return 0


def _run_reference_calibration(
    ref_rows: list[dict],
    *,
    recipe: dict,
    evaluator,
    run_out_dir: Path,
    scoreboard_dir: Path,
    base_dir: Path,
    project_pool_size: int = 1000,
    parallel_workers: int = 16,
    allow_demo: bool = False,
) -> dict:
    """Run reference/classic benchmark controls with Tier-2 enabled and write calibration scoreboard."""
    run_res = run_sharded_funnel(
        rows=ref_rows,
        evaluator=evaluator,
        recipe=recipe,
        out_dir=run_out_dir,
        shard_id=1,
        num_shards=1,
        force_tier2=True,
        allow_demo=allow_demo,
        base_dir=base_dir,
    )
    exp_map = {r["material_id"]: r.get("expected_label", "") for r in ref_rows}
    ref_map = {r["material_id"]: r.get("reference_value", "") for r in ref_rows}
    enriched = [
        {
            **r,
            "expected_label": exp_map.get(r["material_id"], r.get("expected_label", "")),
            "reference_value": ref_map.get(r["material_id"], r.get("reference_value", "")),
            "pred_label": r.get("label", ""),
        }
        for r in run_res
    ]
    scoreboard = compute_sentinel_scoreboard(
        enriched,
        recipe=recipe,
        total_pool_size=project_pool_size,
        parallel_workers=parallel_workers,
    )
    scoreboard_dir.mkdir(parents=True, exist_ok=True)
    sb_path = scoreboard_dir / "sentinel_scoreboard.json"
    sb_path.write_text(json.dumps(scoreboard, indent=2) + "\n", encoding="utf-8")

    # Write reference-only summary CSV so reports always show exact calibration table
    ref_csv = scoreboard_dir / "sentinel_master.csv"
    if enriched:
        fnames: list[str] = []
        for item in enriched:
            for k, v in item.items():
                if not isinstance(v, (dict, list)) and k not in fnames:
                    fnames.append(k)
        with ref_csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fnames, extrasaction="ignore")
            w.writeheader()
            w.writerows(enriched)
    return scoreboard


def cmd_sentinel(args: argparse.Namespace) -> int:
    recipe = load_recipe(args.recipe)
    evaluator = load_evaluator(args.evaluator, recipe, allow_demo=args.allow_demo)
    src_csv = args.sentinel_csv or getattr(args, "pool", None)
    if src_csv is None or not src_csv.is_file():
        print("FAIL [benchmark]: provide --benchmark-csv or --pool with is_reference=True rows", file=sys.stderr)
        return 1
    all_rows = list(csv.DictReader(src_csv.open(encoding="utf-8")))
    if getattr(args, "pool", None) is not None and args.sentinel_csv is None:
        rows = [r for r in all_rows if _is_ref_row(r)]
        if not rows:
            print(f"FAIL [benchmark]: no rows marked is_reference=True found in {src_csv}", file=sys.stderr)
            return 1
    else:
        rows = all_rows

    scoreboard = _run_reference_calibration(
        rows,
        recipe=recipe,
        evaluator=evaluator,
        run_out_dir=args.out_dir,
        scoreboard_dir=args.out_dir,
        base_dir=src_csv.resolve().parent,
        project_pool_size=args.project_pool_size,
        parallel_workers=args.parallel_workers,
        allow_demo=args.allow_demo,
    )
    sb_path = args.out_dir / "sentinel_scoreboard.json"
    print(
        f"[run_hts:benchmark] passed={scoreboard['calibration_passed']} | "
        f"Recall={scoreboard['recall']} Spec={scoreboard['specificity']} "
        f"MAE={scoreboard['proxy_vs_dft_mae']} log10MAE={scoreboard['proxy_vs_dft_log10_mae']} "
        f"rho={scoreboard['proxy_vs_dft_spearman_rho']} | "
        f"vsRef(log10MAE={scoreboard['tier2_vs_ref_log10_mae']}, rho={scoreboard['tier2_vs_ref_spearman_rho']}) | "
        f"issues={scoreboard['issues']} -> {sb_path}"
    )
    return 0 if scoreboard["calibration_passed"] else 1


def _check_sentinel_gate(args: argparse.Namespace) -> tuple[bool, str]:
    if args.skip_sentinel_gate or getattr(args, "calibrate_first", False):
        return True, "DEFERRED_OR_SKIPPED"
    sb_p = args.sentinel_scoreboard
    if sb_p is None:
        sb_p = args.out_dir.resolve().parent / "sentinel" / "sentinel_scoreboard.json"
    if not sb_p.is_file():
        return False, f"Missing benchmark calibration scoreboard at {sb_p} (run `run_hts.py benchmark` or pass `--calibrate-first` / `--skip-sentinel-gate`)"
    sb = json.loads(sb_p.read_text(encoding="utf-8"))
    if not sb.get("calibration_passed", False):
        return False, f"Benchmark calibration FAILED ({sb.get('issues')}); refusing to launch full pool"
    return True, f"PASSED ({sb_p})"


def _generate_overview_and_report(
    pdir: Path,
    recipe: dict,
    rows: list[dict],
    *,
    qa_rep: dict | None = None,
    sb_rep: dict | None = None,
    overview_stem: str = "Fig_screening_overview",
    skip_overview_fig: bool = False,
    language: str = "zh",
) -> tuple[Path, dict | None]:
    """Generate the 3-panel screening overview figure + streamlined 7-step qa/screening_report.md."""
    from lib.screening_report import build_screening_report

    ov_res = None
    ov_relpath = None
    if not skip_overview_fig and rows:
        try:
            from lib.prl_plotting import render_screening_overview_figure

            ov_res = render_screening_overview_figure(pdir, recipe, out_dir=pdir / "figures", stem=overview_stem)
            ov_relpath = f"../figures/PNG_600dpi/{overview_stem}.png"
        except Exception as exc:
            print(f"[run_hts:warn] Could not render overview figure ({exc}); continuing with Markdown report.", file=sys.stderr)

    desc_p = pdir / "descriptors" / "descriptor_audit_summary.json"
    desc_rep = json.loads(desc_p.read_text(encoding="utf-8")) if desc_p.is_file() else None

    report_md = build_screening_report(
        pdir,
        recipe,
        rows,
        qa_report=qa_rep,
        sentinel_scoreboard=sb_rep,
        descriptor_summary=desc_rep,
        overview_fig_relpath=ov_relpath,
        language=language,
    )
    out_dir = pdir / "qa"
    out_dir.mkdir(parents=True, exist_ok=True)
    rep_md_p = out_dir / "screening_report.md"
    rep_md_p.write_text(report_md, encoding="utf-8")
    return rep_md_p, ov_res


def cmd_funnel(args: argparse.Namespace) -> int:
    ok_sent, sent_msg = _check_sentinel_gate(args)
    if not ok_sent:
        print(f"FAIL [benchmark gate]: {sent_msg}", file=sys.stderr)
        return 1

    recipe = load_recipe(args.recipe)
    evaluator = load_evaluator(args.evaluator, recipe, allow_demo=args.allow_demo)
    rows = list(csv.DictReader(args.pool.open(encoding="utf-8")))
    pdir = args.out_dir.resolve().parent

    # Streamlined Step 5->6: prioritize in-pool `is_reference=True` classic materials for calibration first!
    if getattr(args, "calibrate_first", False):
        ref_rows = [r for r in rows if _is_ref_row(r)]
        if not ref_rows:
            print(
                f"FAIL [calibrate-first]: no rows marked is_reference=True in {args.pool}. "
                "Include reference materials via `run_hts.py pool --references-csv ...` or remove --calibrate-first.",
                file=sys.stderr,
            )
            return 1
        sb = _run_reference_calibration(
            ref_rows,
            recipe=recipe,
            evaluator=evaluator,
            run_out_dir=args.out_dir,  # reuse same checkpoints so full-pool run skips recomputing them!
            scoreboard_dir=pdir / "sentinel",
            base_dir=args.pool.resolve().parent,
            project_pool_size=len(rows),
            parallel_workers=max(1, args.num_shards),
            allow_demo=args.allow_demo,
        )
        print(
            f"[run_hts:calibrate-first] N_ref={len(ref_rows)} | passed={sb['calibration_passed']} | "
            f"Recall={sb['recall']} Spec={sb['specificity']} MAE={sb['proxy_vs_dft_mae']} | issues={sb['issues']}"
        )
        if not sb["calibration_passed"]:
            print("FAIL [calibrate-first]: in-pool reference calibration failed; aborting full-pool run.", file=sys.stderr)
            return 1

    res = run_sharded_funnel(
        rows=rows,
        evaluator=evaluator,
        recipe=recipe,
        out_dir=args.out_dir,
        shard_id=args.shard_id,
        num_shards=args.num_shards,
        force_tier2=args.force_tier2,
        allow_demo=args.allow_demo,
        base_dir=args.pool.resolve().parent,
    )
    ok_cnt = sum(1 for r in res if r.get("status") == "OK")
    if args.num_shards == 1:
        master_csv = args.out_dir / "funnel_master.csv"
        n_master = aggregate_funnel_master(args.out_dir, master_csv)
        print(f"[run_hts:funnel] single-shard OK={ok_cnt}/{len(res)} | merged master_rows={n_master}")
        if not getattr(args, "no_auto_report", False) and n_master > 0:
            try:
                master_rows = list(csv.DictReader(master_csv.open(encoding="utf-8")))
                sb_p = pdir / "sentinel" / "sentinel_scoreboard.json"
                sb_rep = json.loads(sb_p.read_text(encoding="utf-8")) if sb_p.is_file() else None
                # Background automatic hard QA gate audit
                qa_rep = evaluate_universal_qa(master_rows, recipe)
                qa_dir = pdir / "qa"
                qa_dir.mkdir(parents=True, exist_ok=True)
                (qa_dir / "universal_qa_report.json").write_text(json.dumps(qa_rep, indent=2) + "\n", encoding="utf-8")

                rep_md_p, ov_res = _generate_overview_and_report(
                    pdir,
                    recipe,
                    master_rows,
                    qa_rep=qa_rep,
                    sb_rep=sb_rep,
                )
                ov_msg = f" | overview={ov_res['paths']['png']}" if ov_res else ""
                print(
                    f"[run_hts:funnel] Auto QA={qa_rep['overall']} | screening_report={rep_md_p}{ov_msg}"
                )
            except Exception as exc:
                print(f"[run_hts:funnel] Auto-report skipped ({exc})", file=sys.stderr)
    else:
        # Multi-shard mode NEVER concurrently overwrites funnel_master.csv; run `run_hts.py merge` after all shards finish!
        print(
            f"[run_hts:funnel] shard {args.shard_id}/{args.num_shards}: OK={ok_cnt}/{len(res)} "
            f"(deferred merge: run `run_hts.py merge --out-dir {args.out_dir}` once all shards finish)"
        )
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    out_csv = args.out or (args.out_dir / "funnel_master.csv")
    n = aggregate_funnel_master(args.out_dir, out_csv)
    if n == 0:
        print(f"FAIL [merge]: no per_material/*.json found under {args.out_dir}", file=sys.stderr)
        return 1
    print(f"[run_hts:merge] Atomically merged {n} checkpoints -> {out_csv}")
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
    print(
        f"[run_hts:qa] Overall: {report['overall']} "
        f"(total={report['n_materials']}, tier2={report['n_tier2_evaluated']}, tier1_filtered={report['n_tier1_filtered']}) -> {rep_path}"
    )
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

    rep_md_p, ov_res = _generate_overview_and_report(
        pdir,
        recipe,
        rows,
        qa_rep=qa_rep,
        sb_rep=sb_rep,
        overview_stem=getattr(args, "overview_stem", "Fig_screening_overview"),
        skip_overview_fig=getattr(args, "skip_overview_fig", False),
        language=getattr(args, "lang", "zh"),
    )

    if ov_res:
        print(
            f"[run_hts:report] Overview figure (QA={ov_res['qa']['passed']}, "
            f"3D_insets={ov_res['meta']['n_crystal_insets']}) -> {ov_res['paths']['png']}"
        )
    print(
        f"[run_hts:report] N={audit_data['n_total']} | chemsys={audit_data['n_unique_chemsys']} | "
        f"polymorph_switches={len(audit_data['polymorph_switches'])} | gray_zone={audit_data['gray_zone_count']} | "
        f"audit={md_p} | screening_report={rep_md_p}"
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
    print(f"  - Resume progress: {prog['completed']}/{prog['pool_size']} ({prog['pct_complete']}%)")
    print(f"  - After array completes, merge atomically via: python3 {Path(__file__).resolve()} merge --out-dir {pdir}/funnel")
    return 0


def cmd_descriptors(args: argparse.Namespace) -> int:
    from lib.descriptor_cv import run_project_descriptor_audit

    pdir = args.project.resolve() if args.project else None
    results_csv = args.results_csv or (pdir / "funnel" / "funnel_master.csv" if pdir else None)
    if results_csv is None or not results_csv.is_file():
        print(f"FAIL [descriptors]: results CSV not found: {results_csv}", file=sys.stderr)
        return 1
    pool_csv = args.pool or (pdir / "pool" / "clean_pool.csv" if pdir else None)
    out_dir = args.out_dir or (pdir / "descriptors" if pdir else results_csv.parent / "descriptors")
    fcols = [c.strip() for c in args.feature_cols.split(",") if c.strip()] if args.feature_cols else None

    summary = run_project_descriptor_audit(
        results_csv=results_csv,
        out_dir=out_dir,
        pool_csv=pool_csv,
        feature_cols=fcols,
        provenance=args.provenance,
        group_col=args.group_col,
        label_col=args.label_col,
    )
    lin = summary["models"]["nested_linear_group_cv"]
    gb = summary["models"]["nested_gbdt_group_cv"]
    print(
        f"[run_hts:descriptors] N={summary['n_samples']} ({summary['n_unique_groups']} chemsys, zero_leakage={summary['zero_group_leakage_verified']}) | "
        f"Linear(ROC={lin['roc_auc']}, PR={lin['pr_auc_ap']}) | GBDT(ROC={gb['roc_auc']}, PR={gb['pr_auc_ap']}) -> {out_dir / 'descriptor_audit_summary.json'}"
    )
    return 0 if summary["audit_qa"]["passed"] else 1


def cmd_plot(args: argparse.Namespace) -> int:
    from lib.prl_plotting import render_campaign_summary_figure, render_screening_overview_figure

    pdir = args.project.resolve()
    recipe = load_recipe(args.recipe or (pdir / "recipe.yaml"))
    out_dir = args.out_dir or (pdir / "figures")
    res = render_campaign_summary_figure(pdir, recipe, out_dir=out_dir, stem=args.stem)
    print(
        f"[run_hts:plot] Summary QA={res['qa']['passed']} | PNG={res['paths']['png']} | "
        f"PDF={res['paths']['pdf']} | SVG={res['paths']['svg']}"
    )
    ok = bool(res["qa"]["passed"])
    if not getattr(args, "no_overview", False):
        ov_stem = getattr(args, "overview_stem", "Fig_screening_overview")
        ov = render_screening_overview_figure(pdir, recipe, out_dir=out_dir, stem=ov_stem)
        print(
            f"[run_hts:plot] Overview QA={ov['qa']['passed']} (3D_insets={ov['meta']['n_crystal_insets']}) | "
            f"PNG={ov['paths']['png']} | PDF={ov['paths']['pdf']} | SVG={ov['paths']['svg']}"
        )
        ok = ok and bool(ov["qa"]["passed"])
    return 0 if ok else 1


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
    from fetch_structures import add_fetch_arguments, run_fetch_from_args

    parser = argparse.ArgumentParser(description="Universal High-Throughput Screening CLI — Streamlined 7-Step Workflow (v2.9.0).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser(
        "fetch",
        help="Step 3a: Fetch crystal CIFs from public databases (OPTIMADE / Materials Project / JARVIS).",
    )
    add_fetch_arguments(p_fetch)
    p_fetch.set_defaults(func=run_fetch_from_args)

    p_pool = sub.add_parser(
        "pool",
        help="Step 3b: Build unified clean pool (auto-dedup + optional classic reference merge via --references-csv).",
    )
    p_pool.add_argument("--recipe", type=Path, required=True)
    p_pool.add_argument("--input-dir", type=Path, required=True)
    p_pool.add_argument("--out", type=Path, required=True)
    p_pool.add_argument("--dropped-out", type=Path, default=None)
    p_pool.add_argument(
        "--references-csv",
        type=Path,
        default=None,
        help="Optional CSV of classic reference controls to merge into the unified pool with is_reference=True.",
    )
    p_pool.set_defaults(func=cmd_pool)

    p_tools = sub.add_parser(
        "tools",
        help="Step 4: Discover local screening tools, GPU/CPU hardware, pre-trained models, DFT binaries & built-in plugins.",
    )
    p_tools.add_argument("--project", type=Path, default=None, help="Project directory (auto-saves local_tools_inventory.json).")
    p_tools.add_argument("--recipe", type=Path, default=None, help="Optional recipe YAML for dependency check.")
    p_tools.add_argument("--scan-dir", type=Path, action="append", default=[], help="Extra directory to scan for trained models (repeatable).")
    p_tools.add_argument("--out", type=Path, default=None, help="Optional JSON output path.")
    p_tools.add_argument("--json", action="store_true", help="Print JSON output.")
    p_tools.set_defaults(func=cmd_tools)

    p_sent = sub.add_parser(
        "benchmark",
        aliases=["sentinel"],
        help="Step 5b: Calibrate screening tool on reference controls (from --pool is_reference=True or --benchmark-csv).",
    )
    p_sent.add_argument("--recipe", type=Path, required=True)
    p_sent.add_argument("--benchmark-csv", "--sentinel-csv", dest="sentinel_csv", type=Path, default=None)
    p_sent.add_argument("--pool", type=Path, default=None, help="Unified clean_pool.csv containing is_reference=True controls.")
    p_sent.add_argument("--evaluator", type=str, required=True)
    p_sent.add_argument("--out-dir", type=Path, required=True)
    p_sent.add_argument("--project-pool-size", type=int, default=1000)
    p_sent.add_argument("--parallel-workers", type=int, default=16)
    p_sent.add_argument("--allow-demo", action="store_true", help="Allow IS_DEMO_ONLY evaluators for dry-run testing.")
    p_sent.set_defaults(func=cmd_sentinel)

    p_fun = sub.add_parser(
        "funnel",
        help="Step 6: Run screening funnel (supports --calibrate-first on in-pool references + auto QA + overview figure + report).",
    )
    p_fun.add_argument("--recipe", type=Path, required=True)
    p_fun.add_argument("--pool", type=Path, required=True)
    p_fun.add_argument("--evaluator", type=str, required=True)
    p_fun.add_argument("--out-dir", type=Path, required=True)
    p_fun.add_argument("--shard-id", type=int, default=1)
    p_fun.add_argument("--num-shards", type=int, default=1)
    p_fun.add_argument("--force-tier2", action="store_true")
    p_fun.add_argument(
        "--calibrate-first",
        action="store_true",
        help="Prioritize is_reference=True controls inside --pool for calibration first; proceed only if calibration passes.",
    )
    p_fun.add_argument("--sentinel-scoreboard", type=Path, default=None, help="Path to benchmark calibration scoreboard JSON.")
    p_fun.add_argument("--skip-sentinel-gate", action="store_true", help="Explicitly bypass benchmark calibration gate.")
    p_fun.add_argument("--allow-demo", action="store_true", help="Allow IS_DEMO_ONLY evaluators for dry-run testing.")
    p_fun.add_argument("--no-auto-report", action="store_true", help="Skip automatic qa/screening_report.md + overview figure generation after single-shard funnel.")
    p_fun.set_defaults(func=cmd_funnel)

    p_mrg = sub.add_parser("merge", help="Stage 2b: Atomically merge multi-shard checkpoints into funnel_master.csv.")
    p_mrg.add_argument("--out-dir", type=Path, required=True, help="Funnel directory containing per_material/*.json.")
    p_mrg.add_argument("--out", type=Path, default=None, help="Output CSV path (default: <out-dir>/funnel_master.csv).")
    p_mrg.set_defaults(func=cmd_merge)

    p_qa = sub.add_parser("qa", help="Stage 3: Universal hard technical QA gatekeeper (exits 1 on FAIL).")
    p_qa.add_argument("--recipe", type=Path, required=True)
    p_qa.add_argument("--results-csv", type=Path, required=True)
    p_qa.add_argument("--out-dir", type=Path, required=True)
    p_qa.set_defaults(func=cmd_qa)

    p_desc = sub.add_parser("descriptors", help="Stage 5: Leak-free 0 K descriptors + Nested chemsys StratifiedGroupKFold (ROC & PR-AUC).")
    p_desc.add_argument("--project", type=Path, default=None)
    p_desc.add_argument("--results-csv", type=Path, default=None)
    p_desc.add_argument("--pool", type=Path, default=None)
    p_desc.add_argument("--feature-cols", type=str, default="")
    p_desc.add_argument("--provenance", type=str, default="strict_0K_static")
    p_desc.add_argument("--group-col", type=str, default="chemsys")
    p_desc.add_argument("--label-col", type=str, default="label")
    p_desc.add_argument("--out-dir", type=Path, default=None)
    p_desc.set_defaults(func=cmd_descriptors)

    p_plot = sub.add_parser("plot", help="Stage 6: Render APS/PRL publication summary + 3-panel screening overview figure (600 dpi PNG + PDF + SVG).")
    p_plot.add_argument("--project", type=Path, required=True)
    p_plot.add_argument("--recipe", type=Path, default=None)
    p_plot.add_argument("--out-dir", type=Path, default=None)
    p_plot.add_argument("--stem", type=str, default="Fig1_hts_summary")
    p_plot.add_argument("--overview-stem", type=str, default="Fig_screening_overview")
    p_plot.add_argument("--no-overview", action="store_true", help="Skip rendering the 3-panel funnel + classification + 2D overview figure.")
    p_plot.set_defaults(func=cmd_plot)

    p_rep = sub.add_parser("report", help="Stages 4-6: Generate qa/screening_report.md, 3-panel overview figure, polymorph switches & reviewer audit_log.md.")
    p_rep.add_argument("--project", type=Path, required=True)
    p_rep.add_argument("--recipe", type=Path, default=None)
    p_rep.add_argument("--results-csv", type=Path, default=None)
    p_rep.add_argument("--export-dashboard", action="store_true")
    p_rep.add_argument("--overview-stem", type=str, default="Fig_screening_overview")
    p_rep.add_argument("--skip-overview-fig", action="store_true", help="Do not render/overwrite the 3-panel overview figure during report generation.")
    p_rep.add_argument("--lang", type=str, choices=["zh", "en"], default="zh", help="Language for verification recommendations in screening_report.md.")
    p_rep.set_defaults(func=cmd_report)

    p_sub = sub.add_parser("submit", help="Generate Slurm array script with /tmp isolation and deferred atomic merge.")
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

    p_kb = sub.add_parser("knowledge", help="Query the distilled 800-paper / 12-domain HTS literature knowledge index.")
    p_kb.add_argument("--domain", type=str, default=None, help="Domain ID such as D01..D12.")
    p_kb.add_argument("--query", type=str, default=None, help="Keyword search across workflows, sentinels, and titles.")
    p_kb.add_argument("--tool", type=str, default=None, help="Filter domains using a specific tool (e.g., pymatgen, Zeo++, VASP).")
    p_kb.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_kb.set_defaults(func=cmd_knowledge)

    p_hull = sub.add_parser("hull", help="Compute thermodynamic convex-hull distance E_hull (meV/atom) via pymatgen.")
    p_hull.add_argument("--candidates", type=Path, required=True, help="CSV with formula and energy_per_atom_eV.")
    p_hull.add_argument("--references", type=Path, default=None, help="Optional reference phases CSV/JSON (must include elemental endpoints).")
    p_hull.add_argument("--out", type=Path, required=True, help="Output CSV enriched with e_hull_meV_atom & decomposition_products.")
    p_hull.add_argument("--energy-col", type=str, default="energy_per_atom_eV")
    p_hull.add_argument("--formula-col", type=str, default="formula")
    p_hull.set_defaults(func=cmd_hull)

    args = parser.parse_args()
    return int(args.func(args))


def cmd_knowledge(args: argparse.Namespace) -> int:
    from lib.knowledge_query import format_knowledge_summary, query_knowledge

    res = query_knowledge(domain=args.domain, query=args.query, tool=args.tool)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(format_knowledge_summary(res))
    return 0


def cmd_hull(args: argparse.Namespace) -> int:
    from lib.thermodynamics import run_hull_cli

    summary = run_hull_cli(
        candidates_csv=args.candidates,
        references_path=args.references,
        out_csv=args.out,
        energy_col=args.energy_col,
        formula_col=args.formula_col,
    )
    print(
        f"[hull] evaluated={summary['n_evaluated']}/{summary['n_candidates']} "
        f"stable(<=50 meV/atom)={summary['n_stable_le_50meV']} -> {summary['out_csv']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
