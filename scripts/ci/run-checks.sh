#!/usr/bin/env bash
# Runs every check this repo has available. Each step announces "== STEP <name>".
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# No network and no credentials here: tests that need them skip themselves.
export RUN_CHECKS_OFFLINE=1

step() { echo "== STEP $1"; }
skip() { echo "-- SKIP: $1"; }
py_has() { command -v "$1" >/dev/null 2>&1; }
npm_script() { [ -f package.json ] && grep -Eq "\"$1\"[[:space:]]*:" package.json; }
has_python_tests() { [ -d tests ] && find tests -name 'test_*.py' -print -quit | grep -q .; }

step lint
ran=0
if py_has ruff && { [ -f pyproject.toml ] || [ -f ruff.toml ] || [ -f .ruff.toml ]; }; then
  ruff check .
  ran=1
fi
if npm_script lint; then npm run --silent lint; ran=1; fi
[ "$ran" = 1 ] || skip "lint: no linter configured yet"

step tipos
ran=0
if npm_script typecheck; then npm run --silent typecheck; ran=1; fi
if py_has mypy && { [ -f mypy.ini ] || { [ -f pyproject.toml ] && grep -q '\[tool\.mypy\]' pyproject.toml; }; }; then
  mypy .
  ran=1
fi
[ "$ran" = 1 ] || skip "tipos: no type checker configured yet"

step tests
echo "-- NOTE tests needing network or secrets are skipped (RUN_CHECKS_OFFLINE=1)"
ran=0
if has_python_tests; then
  if py_has pytest; then
    pytest -q -m "not network"
  else
    python3 -m unittest discover -s tests -p 'test_*.py' -q
  fi
  ran=1
fi
if npm_script test; then npm run --silent test; ran=1; fi
[ "$ran" = 1 ] || skip "tests: no tests yet"

step build
if npm_script build; then
  npm run --silent build
else
  skip "build: no web build configured yet"
fi

step datos
ran=0
if [ -f scripts/validate_data.py ]; then python3 scripts/validate_data.py; ran=1; fi
if [ -f scripts/validate-data.py ]; then python3 scripts/validate-data.py; ran=1; fi
if npm_script validate:data; then npm run --silent validate:data; ran=1; fi
[ "$ran" = 1 ] || skip "datos: no published-data validator yet"

step despliegue
if [ -f deploy/compose.production.yml ] && py_has docker && docker compose version >/dev/null 2>&1; then
  RELEASE=ci docker compose -f deploy/compose.production.yml config -q
else
  skip "despliegue: no compose file or no docker here"
fi

echo "== OK"
