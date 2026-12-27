#!/usr/bin/env bash
# Runs the same checks locally, in the pre-commit hook and in CI.
#
# Usage: tools/check.sh [revision-range]
# The commit hygiene check covers the given range, by default origin/main..HEAD
# when origin/main exists. Secret scanning (gitleaks) runs in CI only; the
# dependency scan (Trivy), the duplicate check (jscpd) and actionlint are skipped
# locally without their tool (tools/install_tools.sh). CodeQL runs in its own workflow.
# The checks and thresholds implement the quality gate of the software factory
# (docs/quality.md).
set -euo pipefail
cd "$(dirname "$0")/.."

need() { # tool
  if command -v "$1" >/dev/null; then
    return 0
  fi
  if [ "${CI:-}" = "true" ]; then
    echo "::error::$1 is not installed; run tools/install_tools.sh" >&2
    exit 1
  fi
  echo "Skipped: $1 is not installed (tools/install_tools.sh). CI runs the check."
  return 1
}

base=""
if git rev-parse --verify --quiet origin/main >/dev/null; then
  base="origin/main"
elif [ "${CI:-}" = "true" ]; then
  echo "::error::origin/main is missing, the coverage of changed lines needs it" >&2
  exit 1
fi

echo "== Lint (ruff)"
uv run ruff check .

echo "== Format (ruff)"
uv run ruff format --check .

echo "== Types (mypy, strict)"
uv run mypy

echo "== Complexity (at most 10 per function)"
uv run python tools/check_complexity.py

echo "== Tests (pytest)"
uv run pytest -q --cov --cov-report=xml

if [ -n "$base" ]; then
  echo "== Coverage of changed lines (at least 80 %)"
  uv run diff-cover coverage.xml --compare-branch="$base" --fail-under=80
fi

echo "== Duplicates (at most 3 %)"
if need jscpd; then
  jscpd --threshold 3 --format python,javascript,css,bash --reporters console,threshold .
fi

echo "== Shell scripts (ShellCheck)"
git ls-files -z '*.sh' | xargs -0 uv run shellcheck --external-sources --severity=warning

echo "== Workflows (actionlint, with ShellCheck from uv.lock)"
if need actionlint; then
  uv run actionlint
fi

echo "== File size (300 lines)"
python3 tools/check_file_size.py

echo "== Import rule (ADR-002)"
python3 tools/check_imports.py

echo "== Action pins (commit SHA)"
python3 tools/check_action_pins.py

echo "== Dependency scan (Trivy)"
python3 tools/check_dependency_scan.py

range="${1:-}"
if [ -z "$range" ] && [ -n "$base" ]; then
  range="$base..HEAD"
fi
if [ -n "$range" ]; then
  echo "== Commit hygiene ($range)"
  python3 tools/check_commit_hygiene.py "$range"
fi
