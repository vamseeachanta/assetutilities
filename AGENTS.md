---
purpose: Shared engineering utilities — project config, unit conversions, calculations, CLI tools
entry_points: [src/assetutilities/engine.py, src/assetutilities/calculation.py, src/assetutilities/cli/]
test_command: uv run python -m pytest tests
depends_on: []
maturity: stable
---
# assetutilities

Source: src/assetutilities/
Key modules: engine.py, calculation.py, calculations/, base_configs/, common/, devtools/
Canonical routing: docs/README.md, docs/maps/assetutilities-operator-map.md, docs/registry/module-routing.yaml, MODULE_STRUCTURE.md
Hygiene gate: bash scripts/hygiene/check-source-hygiene.sh

Publish only synthetic examples and public references. Run `uv run python -m pytest tests` before release.
CI: Python 3.12 only. Pull request checks finish in 2 to 3 minutes: the tests of the touched modules plus the smoke set (`tests.yml`). The full suite runs every night on main (`nightly-full.yml`). A slow test goes to the nightly run; never skip or weaken a check to save time.
