#!/usr/bin/env bash
# Runs the same checks locally, in the pre-commit hook and in CI.
#
# Usage: tools/check.sh [revision-range]
# DogBot's own checks first, then the shared quality gate of the software
# factory (tools/gate.sh, docs/quality.md). Secret scanning (gitleaks) and
# CodeQL run in CI only.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Tests (pytest)"
uv run pytest -q --cov --cov-report=xml

echo "== Import rule (ADR-002)"
python3 tools/check_imports.py

tools/gate.sh "$@"
