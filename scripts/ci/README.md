# Main health and workflow times

The Tests workflow always ran the full fast suite on main by substituting a packaging change for the actual diff. The PR selector missed several report templates and published files. Both events now exercise the same routes. An unavailable push base expands to the full tree. The gallery and strict docs build run once per merge. The hygiene workflow checks the pushed tree and PR head. Gates also checks the PR merge tree.

Expect ordinary PRs around 1–2 minutes, with the full suite once nightly. Core changes still expand to the whole test tree.

Run `python3.12 scripts/ci/main_health.py` with GitHub CLI access. The command prints one JSON record. Exit 0 requires successful push workflows at the current main commit and a successful scheduled run started within 36 hours. This allows 12 hours for scheduling delays. Exit 1 includes incomplete checks and lookup errors. Both normal and `--dry-run` modes are read-only. The log lists test identifiers found in failed job logs, which can be incomplete after a timeout or log expiry. The nightly commit may differ from the current commit.

## Before the changes on 20 December 2026

Sampled up to 30 latest runs per workflow with `gh api repos/{owner}/{repo}/actions/workflows/FILE/runs?per_page=30`. Times in seconds include queueing, from `created_at` to `updated_at` for completed runs excluding skips and cancellations. Shares use all sampled runs. Failed job steps and selected logs identify causes. Cancellation events show which trigger was affected. Forecasts above have yet to be measured on hosted runners.

| Workflow | Runs | Median (s) | Slowest (s) | Cancelled | Failed | Observations |
|---|---:|---:|---:|---:|---:|---|
| `docs.yml` | 30 | 34.5 | 54 | 0 (0.0%) | 0 (0.0%) | — |
| `nightly-full.yml` | 4 | 119 | 121 | 0 (0.0%) | 0 (0.0%) | — |
| `pages.yml` | 30 | 58 | 146 | 7 (23.3%) | 0 (0.0%) | Push cancellations under shared concurrency. |
| `pdf-integration.yml` | 30 | 51 | 82 | 1 (3.3%) | 0 (0.0%) | Superseded PR runs can cancel. |
| `release.yml` | 0 | — | — | — | — | No standalone runs. |
| `source-hygiene.yml` | 30 | 25.5 | 50 | 0 (0.0%) | 0 (0.0%) | — |
| `tests.yml` | 30 | 85 | 110 | 1 (3.3%) | 0 (0.0%) | Superseded PR runs can cancel. |

For pull requests alone, `tests.yml` finished 16 runs with a median of 70 seconds and a maximum of 109 seconds.

GitHub limits [concurrency queues](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency). Pages publications queue in order, up to 100 pending. [Reusable workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations) set timeouts on each executing job.
