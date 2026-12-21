# Main health and workflow times

Pull requests run smoke tests and tests for changed modules. Core changes, main pushes and manual runs cover the full fast suite. Nightly runs include slow tests and benchmark timings. Gates checks PDF workflow triggers, Word output and converter behavior before test selection on every PR. Actual conversion runs on main, nightly and on manual PDF runs.

All three PR workflows cancel superseded runs. See the [runner wait analysis and p95 calculation](pr-wait.md). Gates and the separate PDF integration runs share a test cache keyed by `uv.lock`. The main and PR docs builds share a separate cache keyed by the same lockfile. These jobs omit the default development group. Nightly keeps it. The hygiene workflow checks the pushed tree and PR head. Gates also checks the PR merge tree.

Run `python3.12 scripts/ci/main_health.py` with GitHub CLI access. The command prints one JSON record. Exit 0 requires successful push workflows at the current main commit and a successful scheduled run started within 36 hours. This allows 12 hours for scheduling delays. Exit 1 includes incomplete checks and lookup errors. Both normal and `--dry-run` modes are read-only. The log lists test identifiers found in failed job logs, which can be incomplete after a timeout or log expiry. The nightly commit may differ from the current commit.

## Calculation source

Gates, nightly tests and both documentation builds use the pinned checkout in `.github/actions/calculation-source/action.yml`. Keep that step on the PR branch when updating from main. A local merge updates the files under test after GitHub has already selected the workflow.

For local checks, put the same revision in `.cache/digitalmodel` or add its `src` directory to `PYTHONPATH`. Keep the checkout's root `pyproject.toml` for version lookup. Smoke tests check pipeline, fatigue, units, riser, wellhead and lifecycle cost results in process. Nightly repeats the same arithmetic on the generated HTML.

## Pull request measurements on 21 December 2026

Before this change, the latest 30 PR heads took 82 s at p50 and 186 s at p95. The targets are below 120 s and 180 s respectively. Hosted results after the change are **not established**.

The earlier 98-head sample from 7 to 21 December at 02:12 UTC measured 92 s and 395 s. Its [p95 run](https://github.com/vamseeachanta/assetutilities/actions/runs/50344715941) waited 317 s before Gates started. In the latest sample the [186 s run](https://github.com/vamseeachanta/assetutilities/actions/runs/50729484285) waited 113 s and the [241 s run](https://github.com/vamseeachanta/assetutilities/actions/runs/50729480748) waited 136 s. Both samples predate this patch.

| Hosted sample | Count | p50 (s) | p95 (s) | Maximum (s) |
|---|---:|---:|---:|---:|
| Slowest workflow per PR head, including queue | 30 | 82 | 186 | 241 |
| Latest PR workflow runs, including queue | 30 | 55.5 | 186 | 241 |
| Latest Tests runs, including queue | 30 | 84.5 | 186 | 241 |
| Gates job, excluding queue | 30 | 75.5 | 103 | 105 |
| Selected pytest step in Gates | 30 | 52 | 74 | 77 |

Across all 118 runs on those heads, job execution peaked at 105 s for Gates, 59 s for PDF, 35 s for docs and 26 s for hygiene. Tests was the longest workflow on 27 heads.

Of the latest 30 Tests runs, 21 selected the full fast suite and 29 reported cache hits. Each log listed the 15 slowest pytest phases. Setup for `test_complete_self_contained_gallery` exceeded 5 s in 10 logs and [peaked at 7.05 s](https://github.com/vamseeachanta/assetutilities/actions/runs/50723137839). The two cases of `test_groups_that_share_a_workbook_all_arrive` peaked at 4.89 s and 4.74 s and stay in smoke.

Gates runs its four contract suites before selection and excludes these repeats from the second pytest invocation. All nine tests using the slow gallery subprocess run nightly. Changes to `scripts/build_gallery.py` select the other gallery tests alongside smoke. The lockfile is unchanged. Removing the duplicate Python constraint lets uv verify the lock offline. Omitting the development group reduced the local test environment from 233 to 152 dependencies, excluding the project itself.

### Local comparison with e8c628e

Each time combines both pytest commands from Gates on Python 3.12 with four xdist workers for the selected tests. Three runs per selection used warm environments and the same temporary storage. The measurements exclude dependency setup, runner wait, hygiene, structure and the wheel check. With three observations, nearest-rank p95 is simply the maximum.

| Selection | Before p50 (s) | After p50 (s) | Before p95 (s) | After p95 (s) |
|---|---:|---:|---:|---:|
| Shared code, full fast suite | 97.72 | 72.47 | 97.99 | 79.97 |
| Smoke only | 53.86 | 40.73 | 56.90 | 69.75 |

The slowest smoke run increased despite the lower median. Shared-workbook calls peaked at 10.73 s before and 10.26 s after across both selections. Gallery setup peaked at 7.57 s in the baseline. Local timing varied with machine load.

The revised full selection collected 289 contract cases and 5,213 other cases, with no overlap or omissions. Nightly collected all 5,502 plus 13 slow or PDF cases. All 13 passed separately.

### Repeating the measurement

Locally, run the contract step in `tests.yml`, then its selected-test step with `TARGETS` set to the selector's `xdist_targets` for `.github/workflows/tests.yml` or `docs/guide.md`. Alternate those two inputs three times. Sum the wall times within each run before taking the median.

List `pull_request` runs through the Actions API, newest first. The snapshot spans 19 December 15:23:00 through 21 December 04:38:15 UTC. Include successes, failures and timeouts. Use `updated_at - created_at`, substituting `run_started_at` for the start of a rerun. Group by head SHA and keep the maximum. Use the median and nearest-rank p95 (29th of 30 sorted times). For job and step durations use `completed_at - started_at` from each run's jobs endpoint. Repeat on 30 heads running the new workflow to check both targets.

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
