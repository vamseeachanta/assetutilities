---
purpose: Shared engineering utilities — project config, unit conversions, calculations, CLI tools
entry_points: [src/assetutilities/engine.py, src/assetutilities/calculations/, src/assetutilities/units/, src/assetutilities/cli/]
test_command: "bash scripts/ci/fast_check.sh"
depends_on: []
maturity: stable
---
# assetutilities

## Objective

Shared plumbing (units, file I/O, helpers), so the engines do not duplicate code.

- Serves: Fast, clean flow
- Measure: Duplicate helpers removed; repositories importing it.
- Ecosystem objective: watch real-world work, help with the Deckhand MCP, reach people, do the work, offer paid support, and improve every cycle.
- Seamless rule: each repository states what it hands to the next layer and one measure. Work that moves neither this repository's measure nor an ecosystem objective's measure waits.

## Purpose

Provide the shared, tested building blocks of the engineering repos: unit conversion, seawater and material
constants, offshore calculations (casing, riser, VIV, fatigue, life-cycle cost) and YAML-driven file workflows.
It serves the engineers and agents who build on digitalmodel and worldenergydata, and anyone who imports it from PyPI.
Its calculations reach users as MCP tools on aceengineer.com and through the analyses of the repos that import it.
Every calculation states its units, its valid range and the reference it implements.

## How to pick work

1. Take the highest-priority open issue labelled `agent-ready` (`priority:high`, then medium, then low)
   that no open PR and no `pump/*` or `desk/*` branch references. Issues labelled `mcp-candidate` count too.
2. One issue per PR. Say `Closes #N` only when every acceptance item is met; otherwise `Refs #N`.
   Changelog: add `changelog.d/<issue>-<short-name>.md` (an optional `### Title` line, then list items);
   do not edit `CHANGELOG.md`, so open PRs stop conflicting. The release folds the fragments in (`changelog.d/README.md`).
3. Write the test first; run the tests of the modules you touch (the fast check below).
4. Never merge, never force-push, never close an owner-decision issue. Stop and comment on the issue
   if the work needs credentials, paid data, a new install or an owner decision.

Standing rules: the 10 rules in fleet-ops `harness/AGENTS.md`. This file adds only what is specific to this repo.

## Fast check (run before every PR)

```bash
bash scripts/ci/fast_check.sh
```

It runs the smoke set plus the tests of the modules you touched (same markers, 60 s timeout and quarantine
as CI, Python 3.12), then the source-hygiene and repo-structure checks. About 1 minute; under 3 minutes.
The full suite runs every night on main (`nightly-full.yml`). A test over 5 s on the GitHub runner gets
`@pytest.mark.slow` and runs only nightly; never skip or weaken a check to save time.

## Layout

| Path | What it holds |
|---|---|
| `src/assetutilities/` | The library: `engine.py`, `calculations/`, `units/`, `constants/`, `base_configs/`, `common/`, `devtools/` |
| `tests/` | Tests; `tests/unit`, `tests/data_store`, `tests/hygiene` and `tests/ci` form the smoke set |
| `docs/` | Module docs |

Where each module lives and which tests and docs go with it: `docs/README.md`, `docs/maps/assetutilities-operator-map.md`,
`docs/registry/module-routing.yaml` and `MODULE_STRUCTURE.md`.

## Repo rules

- This repo is public. Publish only synthetic examples and public references.
- A calculation changes only with a test case traced to its cited reference.
- New top-level paths must be listed in `config/repo_structure.yml`.
