#!/bin/sh
# One-command quickstart for universal-hts (Stages 0 -> 6 + Offline HTML Dashboard + PRL Vector Figures).
#
# Usage:
#   sh examples/quickstart_seko2015.sh            # Fast CPU/no-GPU end-to-end 7-stage walkthrough (~5 s)
#   sh examples/quickstart_seko2015.sh --full-gpu # Real MatterSim-5M + Phono3py 10-sentinel benchmark (~80 s on GPU)
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)"
S="${REPO_ROOT}/skills/universal-hts/scripts"
CASE_DIR="${REPO_ROOT}/skills/universal-hts/references/literature_cases/seko_2015_prl_kappa_l"
OUT_DIR="${REPO_ROOT}/.quickstart_seko2015_run"

MODE="${1:-fast}"
rm -rf "${OUT_DIR}"
mkdir -p "${OUT_DIR}/pool" "${OUT_DIR}/sentinel" "${OUT_DIR}/funnel" "${OUT_DIR}/qa" "${OUT_DIR}/descriptors" "${OUT_DIR}/figures"

echo "================================================================="
echo " universal-hts Quickstart — Seko et al. (PRL 2015) 7-Stage Demo"
echo "================================================================="

echo "\n[Step 0] Probing recipe dependencies..."
python3 "${S}/check_env.py" --recipe "${CASE_DIR}/recipe.yaml"

cp "${CASE_DIR}/recipe.yaml" "${OUT_DIR}/recipe.yaml"

echo "\n[Stage 0] Cleaning & deduplicating 10 golden Materials Project CIFs..."
python3 "${S}/run_hts.py" pool \
  --recipe "${OUT_DIR}/recipe.yaml" \
  --input-dir "${CASE_DIR}/sentinels/cifs" \
  --out "${OUT_DIR}/pool/clean_pool.csv" \
  --dropped-out "${OUT_DIR}/pool/dropped.csv"

if [ "${MODE}" = "--full-gpu" ]; then
  echo "\n[Stage 1 & 2] Running REAL MatterSim-5M + Phonopy Slack + Phono3py 3-phonon BTE..."
  python3 "${S}/run_hts.py" sentinel \
    --recipe "${OUT_DIR}/recipe.yaml" \
    --sentinel-csv "${CASE_DIR}/sentinels/sentinel_pool.csv" \
    --evaluator "${CASE_DIR}/evaluator.py" \
    --out-dir "${OUT_DIR}/sentinel"
  cp -r "${OUT_DIR}/sentinel/per_material" "${OUT_DIR}/funnel/per_material"
  cp "${OUT_DIR}/sentinel/sentinel_master.csv" "${OUT_DIR}/funnel/funnel_master.csv"
else
  echo "\n[Stage 1 & 2] Running fast CPU/no-GPU end-to-end walkthrough (--allow-demo)..."
  python3 "${S}/run_hts.py" sentinel \
    --recipe "${OUT_DIR}/recipe.yaml" \
    --sentinel-csv "${CASE_DIR}/sentinels/sentinel_pool.csv" \
    --evaluator builtin_demo --allow-demo \
    --out-dir "${OUT_DIR}/sentinel" || true
  python3 "${S}/run_hts.py" funnel \
    --recipe "${OUT_DIR}/recipe.yaml" \
    --pool "${OUT_DIR}/pool/clean_pool.csv" \
    --evaluator builtin_demo --allow-demo --skip-sentinel-gate \
    --out-dir "${OUT_DIR}/funnel"
fi

echo "\n[Stage 3] Running Hard Technical QA Gate (G0-G6)..."
python3 "${S}/run_hts.py" qa \
  --recipe "${OUT_DIR}/recipe.yaml" \
  --results-csv "${OUT_DIR}/funnel/funnel_master.csv" \
  --out-dir "${OUT_DIR}/qa" || true

echo "\n[Stage 5] Running Leak-Free 0 K Descriptors + Nested chemsys Group-CV..."
if [ "${MODE}" = "--full-gpu" ]; then
  python3 "${S}/run_hts.py" descriptors \
    --project "${OUT_DIR}" \
    --pool "${CASE_DIR}/sentinels/sentinel_pool.csv"
else
  python3 "${S}/run_hts.py" descriptors \
    --project "${OUT_DIR}" \
    --results-csv "${CASE_DIR}/sentinels/sentinel_pool.csv" \
    --label-col expected_label
fi

echo "\n[Stage 6] Generating Reviewer Audit Report, Offline Dashboard & APS/PRL Vector Figures..."
python3 "${S}/run_hts.py" report --project "${OUT_DIR}" --export-dashboard
python3 "${S}/run_hts.py" plot --project "${OUT_DIR}"

echo "\n================================================================="
echo " DONE! Open your interactive offline dashboard:"
echo "   ${OUT_DIR}/qa/dashboard.html"
echo " Or inspect your APS/PRL 600 dpi PNG + PDF + SVG figures:"
echo "   ${OUT_DIR}/figures/"
echo "================================================================="
