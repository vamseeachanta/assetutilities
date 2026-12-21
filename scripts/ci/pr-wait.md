# Pull request runner waits, 21 December 2026

Waiting for hosted runners accounted for 315 to 578 seconds on the six slowest heads.
Sharing the Gates runner with the PDF checks reduces runner requests from four to three
when docs run and from three to two otherwise. The estimated p95 falls from 395 to 333 seconds
if the combined job gets the first of the two runner slots. The measured effect is **not established**.

## Evidence

The [Actions history](https://github.com/vamseeachanta/assetutilities/actions?query=event%3Apull_request)
from 7 to 21 December 2026 at 06:11 UTC contained 431 runs. Keep 408 successes and 5 failures,
excluding 18 cancellations. Measure seconds from creation to update, starting at
`run_started_at` for reruns. Take the maximum by head SHA across all workflows.
The 103 heads have a median of 95 seconds. Nearest-rank p95 is rank
ceil(103 × 0.95) = 98 ascending, sixth slowest.

The two earlier 14-day windows ending at 02:12 and 04:54:20 UTC reproduce the reported
p95 values of 395 and 353 seconds. Going from 98 to 101 heads moved the rank from
fifth to sixth slowest. A new [414-second run](https://github.com/vamseeachanta/assetutilities/actions/runs/50737566177)
then shifted 395 seconds back to sixth place.

Times below are seconds. Wait ends at job start and includes dispatch. Run ends at job
completion. GitHub can take another second to finalize a workflow.

| Slowest workflow on head | Total | Wait | Run | Gates selection | Selected pytest |
|---|---:|---:|---:|---|---:|
| [Tests](https://github.com/vamseeachanta/assetutilities/actions/runs/50342215778) | 668 | 578 | 90 | Full | 59 |
| [Source Hygiene](https://github.com/vamseeachanta/assetutilities/actions/runs/50343102122) | 588 | 572 | 15 | [Full](https://github.com/vamseeachanta/assetutilities/actions/runs/50343102118) | 48 |
| [Tests](https://github.com/vamseeachanta/assetutilities/actions/runs/50343588340) | 487 | 391 | 96 | Full | 60 |
| [Tests](https://github.com/vamseeachanta/assetutilities/actions/runs/50352769409) | 468 | 415 | 52 | Modules | 25 |
| [Tests](https://github.com/vamseeachanta/assetutilities/actions/runs/50737566177) | 414 | 315 | 98 | Full | 68 |
| [Tests](https://github.com/vamseeachanta/assetutilities/actions/runs/50344715941) | 395 | 317 | 77 | Full | 46 |

All six Gates logs show uv cache hits and successful pytest completion. Five heads
arrived between 16:48 and 17:45 UTC on 18 December. The cause of the shared runner backlog
is **not established**. Two other heads show Git connection timeouts during
[checkout](https://github.com/vamseeachanta/assetutilities/actions/runs/50380745138)
and [base fetch](https://github.com/vamseeachanta/assetutilities/actions/runs/50379320568).

## Coverage

Gates runs the PDF trigger, Word output and converter unit tests before selecting modules.
Only a successful PDF step removes those two files from the later pytest invocation.
On Python 3.12, comparing collected test IDs for a full selection gave 5,518 cases
before the split and 35 + 5,483 after, with no overlap or omissions.
The independent head scan and merge checks remain in place.

## Replay

Pair a single-job Gates run with a PDF run created on the same head in the same second
(101 pairs). Use the jobs endpoint for each run. Keep all unpaired runs and other
workflows unchanged. For each pair, replace the two durations with

    min(Gates wait, PDF wait) + Tests total − Gates wait
        + PDF trigger test time + Word and converter unit test time

This charges both test steps in full and gives no credit for avoiding repeated tests.
It assumes the first available runner can take the combined job. It gives no credit
for capacity freed on later heads. Historical PDF jobs included conversion until
[the earlier change](https://github.com/vamseeachanta/assetutilities/pull/349).
Conversion already runs on main, nightly and manual PDF runs.

For the old p95 head the [PDF job](https://github.com/vamseeachanta/assetutilities/actions/runs/50344715999)
waited 175 seconds. The projected duration is 175 + (395 − 317) + 2 + 5 = 260 seconds,
above the other workflows at 226 and 210 seconds. Recompute each head maximum and
sort again. The six largest are 648, 588, 475, 380, 366 and **333 seconds**.
Source Hygiene now determines p95. The replay median is 94 seconds.

If Gates keeps its original wait in every pair, the median is 101 seconds and p95
is **402 seconds**. Runner assignment is outside the workflow's control. Compare
another 14 days of hosted runs after rollout before claiming a reduction.
