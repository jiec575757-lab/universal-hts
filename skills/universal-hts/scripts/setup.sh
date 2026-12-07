#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)"

echo "[universal-hts] Skill root: ${SKILL_DIR}"
python3 "${SKILL_DIR}/scripts/check_env.py"
python3 "${SKILL_DIR}/scripts/list_recipes.py"

if command -v pytest >/dev/null 2>&1; then
  pytest "${SKILL_DIR}/scripts/tests" -q
else
  echo "[universal-hts] pytest not found. Install via: pip install pytest"
fi
