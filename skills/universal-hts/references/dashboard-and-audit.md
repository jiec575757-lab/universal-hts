# Campaign Progress Dashboard & Independent Scientific Audit

`universal-hts` ships a zero-dependency visual campaign dashboard (`scripts/dashboard.py`) and an automated scientific audit report builder (`run_hts.py report`).

## 1. Live Local Dashboard (Interactive Review)

```bash
python3 <skill>/scripts/run_hts.py dashboard --project <project_slug> --port 8765
```
Open `http://127.0.0.1:8765/` in your browser to inspect:
- 7-stage progress strip (`Stage 0 → Stage 6`),
- Screening funnel attrition bars (`Clean → Completed → Tier-2 OK → Positive Hits`),
- Stage 1 sentinel calibration metrics (`Recall`, `Specificity`, `Proxy MAE`, `Est. Walltime`),
- Stage 3 hard technical QA gate traffic lights (`G1–G5`),
- Stage 4 automatically discovered same-composition polymorph switches,
- Searchable, filterable material results table.

## 2. Offline Single-File HTML Export (Headless HPC Friendly)

On remote HPC clusters without a browser, export a portable single-file HTML snapshot:

```bash
python3 <skill>/scripts/run_hts.py dashboard \
  --project <project_slug> \
  --export-html <project_slug>/qa/dashboard.html
```

Copy `qa/dashboard.html` locally and open it in any browser—no server or internet connection required.

## 3. Automated Scientific Audit (`run_hts.py report`)

```bash
python3 <skill>/scripts/run_hts.py report \
  --project <project_slug>
```
Produces:
- `qa/audit_summary.json` (cohort distributions, polymorph switches, gray-zone counts),
- `qa/audit_log.md` (reviewer-grade markdown checklist covering proxy accuracy framing, polymorph pairs, gray-zone sensitivity, and mandatory approximation checks).
