# assetutilities

assetutilities is a Python library of shared engineering utilities: YAML-driven workflows, file, CSV, Excel, PDF and YAML handling, engineering calculations, unit conversion and plotting. Other engineering repos import it; you can also run its workflows from a YAML file.

## Objective

Shared plumbing (units, file I/O, helpers), so the engines do not duplicate code.

- Serves: Fast, clean flow
- Measure: Duplicate helpers removed; repositories importing it.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.

## Quick start

Needs Python 3.9 or later (CI uses 3.12) and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/vamseeachanta/assetutilities.git
cd assetutilities
uv sync
cd examples/workflows/csv_utilities
uv run python -m assetutilities input.yml
```

Each workflow is one YAML file. Its `basename` key picks the runner, and the block under that key holds the inputs. The run writes `logs/` and `results/` next to the input file. `examples/workflows/` has one worked input per runner (CSV, Excel, PDF, Word, YAML, zip, plots, Git and more).

## Riser and pipeline calculations

The [function map](docs/audits/riser-pipeline-347.md) lists the digitalmodel
imports and compares the existing methods. Old imports emit a
`DeprecationWarning`. Calling a moved calculation or the VIV screen requires
the [paired digitalmodel revision](https://github.com/vamseeachanta/digitalmodel/commit/bbcc38728f33ef1da278bd6e321013fccde2c21d)
or a version containing it. Other utilities work independently.

With both source trees available, put digitalmodel's `src` on the Python
path before running the tests, gallery or calculations. For adjacent
checkouts on Python 3.12, run this from the assetutilities root.

```bash
export PYTHONPATH="$PWD/../digitalmodel/src${PYTHONPATH:+:$PYTHONPATH}"
```

## Package layout

The package is under `src/assetutilities/`.

| Area | What it holds |
|---|---|
| `engine.py`, `engine_registry.py` | Reads the YAML input and dispatches it to the registered runner |
| `calculations/`, `math_helpers.py` | Casing, wellhead fatigue, life-cycle cost and compatibility imports for riser and pipeline screens |
| `units/`, `constants/` | Unit conversion, quantities, materials, casing grades, seawater properties |
| `modules/` | Workflow runners: CSV, Excel, PDF, Git, YAML, zip, data exploration |
| `common/` | File management, data, YAML, visualization, report generation |
| `base_configs/` | YAML configuration templates shipped in the wheel |
| `cli/`, `devtools/` | Command-line helpers and developer tools |

Where to change what: [docs/README.md](docs/README.md) has the routing table by issue type. Module by module: `docs/maps/assetutilities-operator-map.md`, `docs/registry/module-routing.yaml` and `MODULE_STRUCTURE.md`.

## Development

### First run on a shared workstation

- Check that Git, Bash, uv and Python 3.12 are on the path. Work on a
  feature branch in the existing checkout. Confirm `git status --short`
  before editing and keep local configuration and data outside Git.
- Locate the shared digitalmodel repository. The command below assumes
  adjacent repositories. It exports just the version metadata and Python
  sources from the commit pinned by CI into the ignored `.cache/digitalmodel`
  directory. Local edits and the current branch in digitalmodel stay intact.
- From the assetutilities root, run the following commands for a first check.

```bash
uv run --locked --no-dev --group test --python 3.12 python scripts/maintenance/prepare_calculation_source.py ../digitalmodel
bash scripts/ci/fast_check.sh
```

Expect `fast_check: passed`. A missing revision requires fetching the
pinned commit in the shared repository. The helper refuses to overwrite
an existing cache. Compare its `.cache/digitalmodel/REVISION` with
[`action.yml`](.github/actions/calculation-source/action.yml) before reusing
it. Keep any older cache under a different name when updating the pin.
The test command gives the cache precedence over `PYTHONPATH`.

### Development tools

```bash
uv sync --group dev
uv run pre-commit install
```

Do not set `core.hooksPath`; it stops Git from running the installed hooks.
The secret scan uses the repo's `.gitleaks.toml` locally and in CI.
The bandit baseline, `config/quality/bandit-baseline-assetutilities.json`, is empty and suppresses nothing.

A pull request runs the smoke set (`tests/unit`, `tests/data_store`, `tests/hygiene`, `tests/ci`) plus the tests of the modules it touches, on Python 3.12. To run the same checks locally:

```bash
git diff --name-only origin/main...HEAD | python3 scripts/ci/select_test_targets.py --files-from -
uv run --group test python -m pytest <xdist_targets printed above> -q -n logical --benchmark-disable
bash scripts/hygiene/check-source-hygiene.sh
uv run python scripts/maintenance/verify_repo_structure.py
```

The full suite runs every night on main.

Do not commit backups (`*.bak`, `*.orig`), caches, run outputs or scratch files. The hygiene check fails if any are tracked.

## Large files

Large, rarely used files are kept in a content-addressed store, not in git. `data-manifest/MANIFEST.tsv` lists them. Client or project originals never go into this public repo; they stay in their owning private repo.

Point the fetch script at the store with `ACE_DATA_ROOT` (local) or `ACE_DATA_HOST` plus `ACE_DATA_ROOT` (over SSH). There are no machine defaults.

| Command | What it does |
|---|---|
| `python scripts/fetch_data.py --list` | Lists the files in the manifest |
| `python scripts/fetch_data.py 'docs/sub_mathcad/*'` | Restores matching files |
| `python scripts/fetch_data.py --all` | Restores every file |
| `python scripts/fetch_data.py --verify --all` | Checks local copies against the manifest |

A restore checks size and SHA-256 and never overwrites a tracked file. With no store reachable, it prints a message and changes nothing; add `--require-store` to make that an error.

What moves to the store: a non-source file over 1 MB that no code or test uses, and a used file unchanged for 90 days (fetched on demand). Files under 1 MB stay unless superseded, re-downloadable or private. The pre-commit hook blocks any added file over 1,000 KB.

## Licence

MIT; see [LICENSE](LICENSE).
