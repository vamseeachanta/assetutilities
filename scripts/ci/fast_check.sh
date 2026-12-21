#!/usr/bin/env bash
# One command to run before opening a pull request (about 1 to 3 minutes).
# Runs what the PR gate runs for the files changed against origin/main:
# the smoke set plus touched-module tests (same markers, timeout and
# quarantine as CI), the source-hygiene check and the repo-structure check.
# Usage: bash scripts/ci/fast_check.sh [base-ref]
set -euo pipefail
export UV_PYTHON=3.12 UV_LOCKED=true UV_NO_DEV=true
cd "$(git rev-parse --show-toplevel)"
# Reuse the calculation-source checkout when running the gate locally.
if [[ -d .cache/digitalmodel/src/digitalmodel ]]; then
  export PYTHONPATH="$PWD/.cache/digitalmodel/src${PYTHONPATH:+:$PYTHONPATH}"
fi
base="${1:-origin/main}"
if [[ "$base" == origin/main ]]; then git fetch -q origin main; fi
if ! git rev-parse --verify -q "$base" >/dev/null; then
  echo "fast_check: base ref $base not found; fetch it or pass one as the first argument" >&2; exit 2
fi
committed=$(git diff --no-renames --name-only "$base"...HEAD) || { echo "fast_check: cannot diff against $base" >&2; exit 2; }
changed=$( { printf '%s\n' "$committed"; git diff --no-renames --name-only HEAD; git ls-files --others --exclude-standard; } | sort -u)
selection=$(printf '%s\n' "$changed" | python3.12 scripts/ci/select_test_targets.py --files-from -)
echo "$selection"
targets=$(printf '%s\n' "$selection" | sed -n 's/^xdist_targets=//p')
deselect=()
if [ -f scripts/ci/quarantine.txt ]; then
  while read -r node; do deselect+=(--deselect "$node"); done \
    < <(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' scripts/ci/quarantine.txt)
fi
# shellcheck disable=SC2086 # targets is a space-separated list
uv run --group test python -m pytest ${targets:-tests/unit} -q -n logical --tb=short \
  --benchmark-disable --timeout=60 -m "not slow and not live_data and not pdf_integration" \
  "${deselect[@]}"
bash scripts/hygiene/check-source-hygiene.sh
uv run python scripts/maintenance/verify_repo_structure.py
echo "fast_check: passed"
