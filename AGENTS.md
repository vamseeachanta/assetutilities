---
purpose: Shared engineering utilities — project config, unit conversions, calculations, CLI tools
entry_points: [src/assetutilities/engine.py, src/assetutilities/calculation.py, src/assetutilities/cli/]
test_command: uv run python -m pytest tests
depends_on: []
maturity: stable
---
# assetutilities

Standing rules: the 10 rules in fleet-ops `harness/AGENTS.md`. This file adds only what is specific to this repo.

## Layout

| Path | What it holds |
|---|---|
| `src/assetutilities/` | The library: `engine.py`, `calculation.py`, `calculations/`, `units/`, `base_configs/`, `common/`, `devtools/` |
| `tests/` | Tests; `tests/unit`, `tests/data_store`, `tests/hygiene` and `tests/ci` form the smoke set |
| `docs/` | Module docs |

Where each module lives and which tests and docs go with it: `docs/README.md`, `docs/maps/assetutilities-operator-map.md`, `docs/registry/module-routing.yaml` and `MODULE_STRUCTURE.md`.

## PR check

Python 3.12. A PR runs the smoke set plus the tests of the touched modules (2 to 3 minutes; `.github/workflows/tests.yml`).
Run the same selection locally before pushing:

```bash
git diff --name-only origin/main...HEAD | python3 scripts/ci/select_test_targets.py --files-from -
uv run --group test python -m pytest <xdist_targets printed above> -q -n logical --benchmark-disable \
  --timeout=60 -m "not slow and not live_data and not pdf_integration"
bash scripts/hygiene/check-source-hygiene.sh
uv run python scripts/maintenance/verify_repo_structure.py
```

The full suite runs every night on main (`nightly-full.yml`). A test over 5 s on the GitHub runner gets `@pytest.mark.slow` and runs only nightly; never skip or weaken a check to save time.

## Repo rules

- This repo is public. Publish only synthetic examples and public references.
- New top-level paths must be listed in `config/repo_structure.yml`.
