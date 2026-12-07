#!/usr/bin/env python3
"""Zero-dependency live Web Dashboard & standalone offline HTML exporter for universal-hts campaigns."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_HTML = SKILL_ROOT / "assets" / "dashboard" / "index.html"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.recipe_loader import load_recipe
from lib.slurm_ops import summarize_checkpoint_progress


def collect_campaign_state(project_dir: Path) -> dict[str, Any]:
    """Assemble live telemetry snapshot from a universal-hts campaign directory."""
    pdir = project_dir.resolve()
    recipe = None
    recipe_p = pdir / "recipe.yaml"
    if recipe_p.is_file():
        try:
            recipe = load_recipe(recipe_p)
        except Exception:
            recipe = None

    clean_csv = pdir / "pool" / "clean_pool.csv"
    dropped_csv = pdir / "pool" / "dropped.csv"
    kept_n = sum(1 for _ in csv.DictReader(clean_csv.open(encoding="utf-8"))) if clean_csv.is_file() else 0
    drop_n = sum(1 for _ in csv.DictReader(dropped_csv.open(encoding="utf-8"))) if dropped_csv.is_file() else 0

    sentinel = None
    sb_p = pdir / "sentinel" / "sentinel_scoreboard.json"
    if sb_p.is_file():
        sentinel = json.loads(sb_p.read_text(encoding="utf-8"))

    qa = None
    qa_p = pdir / "qa" / "universal_qa_report.json"
    if qa_p.is_file():
        qa = json.loads(qa_p.read_text(encoding="utf-8"))

    audit = None
    au_p = pdir / "qa" / "audit_summary.json"
    if au_p.is_file():
        audit = json.loads(au_p.read_text(encoding="utf-8"))

    funnel_dir = pdir / "funnel"
    progress = summarize_checkpoint_progress(kept_n, funnel_dir)

    rows: list[dict[str, Any]] = []
    master_csv = funnel_dir / "funnel_master.csv"
    if master_csv.is_file():
        rows = list(csv.DictReader(master_csv.open(encoding="utf-8")))
    elif (funnel_dir / "per_material").is_dir():
        for fp in sorted((funnel_dir / "per_material").glob("*.json")):
            try:
                rows.append(json.loads(fp.read_text(encoding="utf-8")))
            except Exception:
                pass

    return {
        "project_name": pdir.name,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "recipe": recipe,
        "pool_counts": {"scanned": kept_n + drop_n, "kept": kept_n, "dropped": drop_n},
        "sentinel": sentinel,
        "progress": progress,
        "qa": qa,
        "audit": audit,
        "rows": rows,
    }


def export_static_html(project_dir: Path, out_html: Path) -> Path:
    """Export a self-contained single-file interactive HTML dashboard (works offline & on headless HPC)."""
    state = collect_campaign_state(project_dir)
    tpl = TEMPLATE_HTML.read_text(encoding="utf-8")
    rendered = tpl.replace("__EMBEDDED_STATE_JSON__", json.dumps(state, ensure_ascii=False))
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(rendered, encoding="utf-8")
    return out_html


def make_handler(project_dir: Path):
    html_live = TEMPLATE_HTML.read_text(encoding="utf-8").replace("__EMBEDDED_STATE_JSON__", "null")

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/index.html"):
                body = html_live.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path.startswith("/api/state"):
                body = json.dumps(collect_campaign_state(project_dir), ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

    return _Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Live Web Dashboard & offline HTML exporter for universal-hts.")
    parser.add_argument("--project", type=Path, required=True, help="Path to universal-hts campaign directory.")
    parser.add_argument("--export-html", type=Path, default=None, help="Export standalone offline HTML instead of starting server.")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if args.export_html is not None:
        out_p = export_static_html(args.project, args.export_html)
        print(f"[dashboard] Exported standalone HTML dashboard -> {out_p}")
        return 0

    server = HTTPServer((args.host, args.port), make_handler(args.project))
    print(f"[dashboard] Live campaign dashboard running at http://{args.host}:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
