# assetutilities docs

Start here to find where a change belongs. The table gives the source, tests and docs for each kind of issue.

## Issue routing

| Issue type | Source path | Tests path | Docs path |
|---|---|---|---|
| calculations | `src/assetutilities/calculations/`, `src/assetutilities/calculation.py` | `tests/benchmarks/`, focused calculation tests | `docs/README.md`, `docs/maps/assetutilities-operator-map.md` |
| file and YAML utilities | `src/assetutilities/common/`, `src/assetutilities/modules/yml_utilities/` | `tests/unit/test_common_*.py`, `tests/modules/yml_utilities/` | `docs/modules/`, `docs/modules/yml_utilities/` |
| unit conversion | `src/assetutilities/units/`, `src/assetutilities/constants/` | `tests/unit/test_quantity.py`, `tests/unit/test_registry.py`, `tests/unit/test_constants.py` | `docs/README.md`, `docs/registry/module-routing.yaml` |
| CLI and agent commands | `src/assetutilities/cli/`, `src/assetutilities/agent_os/` | `tests/bash-setup/`, focused CLI tests when added | `docs/commands/`, `docs/modules/agent-os/` |
| offline agent configuration and prompts | `src/assetutilities/agent_os/agent_config.py` | `tests/agent_os/test_agent_config.py` | [Agent configuration workflow](modules/ai/agents-index.md) |
| data processing and exploration | `src/assetutilities/modules/data_exploration/`, `src/assetutilities/common/data*.py` | `tests/modules/data_exploration/`, common data unit tests | `docs/modules/` |
| visualization | `src/assetutilities/common/visualization*.py` | `tests/unit/test_visualization*.py`, `tests/modules/visualization/` | `docs/modules/visualization/` |
| developer tooling | `src/assetutilities/devtools/`, `scripts/` | focused devtool or script tests | `src/assetutilities/devtools/README.md` |

## Which files to trust

These files are kept current, and tests check them:

- `README.md` and this file, `docs/README.md`
- `MODULE_STRUCTURE.md`: the package folders under `src/assetutilities/`
- `docs/maps/assetutilities-operator-map.md`: source, tests and docs for each module
- `docs/registry/module-routing.yaml`: the same map in machine-readable form
- `scripts/hygiene/check-source-hygiene.sh`: the hygiene check

Everything else is raw inventory or background reading, for example `docs/sub_data/`, `docs/sub_hardware/` and the run outputs under `tests/modules/**/results/`. Use it to find things, not to decide paths. If it disagrees with a file above, follow the file above and fix whichever is stale.

## Guides

| Guide | What it covers |
|---|---|
| [Offline workflows](modules/offline-workflows.md) | PDF, CSV, text and Git workflows: inputs, worked answers, outputs and limits |
| [Run in place and track source files](sub_shell/source_file_workflow.html) | Keep generated folders out of git with a reusable `.gitignore` |
| [Engine registry](modules/engine-registry.html) | Registering a runner, compatibility, and a custom-workflow example |
| [Data inventory](modules/data_inventory.html) | Read-only consolidation planning with `src/assetutilities/data_inventory.py` |
| [Offline domain tests and live-data opt-in](sub_ci-cd/network-tests.md) | Which tests need the network and how to select them |
| [Package releases to PyPI](sub_release/pypi.md) | Build helper, tag workflow and maintainer setup |
| [Compound Engineering trial](evaluations/compound-engineering-trial.html) | Evidence format and pending live-trial procedure ([epic](https://github.com/vamseeachanta/assetutilities/issues/81)); plugin effectiveness is NOT_EVALUATED until a live trial is reviewed |

## Hygiene

- Do not track `*.bak` or `*.orig` files, caches, run outputs or scratch files.
- Before pushing a routing or hygiene change, run `bash scripts/hygiene/check-source-hygiene.sh` and
  `uv run python -m pytest tests/docs/test_assetutilities_routing_contract.py tests/hygiene/test_no_backup_artifacts_tracked.py`.

Reference material moved to the cold-data store on 2026-10-11; `data-manifest/MANIFEST.tsv` lists it.
