# Can the four trial commands run read-only?

**Exclude the default commands from a read-only trial.** The instructions
at the [June snapshot][source] include edits or allow them during diagnosis.
These are source findings for [#84][issue]. No plugin was installed or invoked.

| Skill | Verdict for this trial | What to check before a live run |
|---|---|---|
| [ce-code-review][review] | Conditional | `mode:report-only` is ignored. The interactive default may apply fixes. `mode:agent` skips application but dispatches reviewers and saves reports. Confirm that the caller also skips application. |
| [ce-debug][debug] | Conditional | A reproduction test can be written before the diagnosis-only choice. Supply an existing reproduction and restrict writes from the start. |
| [ce-simplify-code][simplify] | Drop | Step 3 directs the reviewers' caller to edit the code. The workflow has no review-only step that terminates there. |
| [ce-doc-review][doc] | Drop | Headless review still applies some edits. Interactive review can apply them before offering a report. |

## Manual comparison on assetutilities

At `15cf590`, a single reviewer followed the four review questions against the
test selection diagnostic and the evaluation procedure.
Reproduce the diagnostic from the repository root at that commit.

```bash
python scripts/diagnostics/explain_test_targets.py \
  tests/evaluation/test_compound_trial.py tests/test_branch_hygiene.py \
  docs/reports/modules/acalculations/report.html docs/guide.md
```

- **Code review.** The first three rows say `unclassified` even though the
  selector chooses the evaluation suite, the individual test and the
  calculations suite respectively. The guide is a genuine skip.
- **Debugging.** The selector already knows these routes.
  `scripts/diagnostics/explain_test_targets.py` omits suite, root test and
  prefix routes in `_reason`. An exact contract such as `docs/README.md`
  gives the right explanation. Changing the CI target list would fix nothing.
- **Simplification.** Reuse the single-path selection for suite detection.
  Reimplementing the selector's directory scan risks a second drift.
- **Document review.** The [historical evaluation procedure](https://github.com/vamseeachanta/assetutilities/blob/51291a9058b4d7aa84723005339b523e097e7bd2/docs/evaluations/compound-engineering-trial.html#L117)
  called for report-only mode. #367 replaced that instruction with a
  [check of each skill’s write behavior](compound-engineering-trial.html). Only the
  code-review command describes a mode that explicitly skips applying edits,
  and its old flag is ignored. Check the exact revision before each trial.

The diagnostic mismatch and the unsafe trial instruction are actionable.
The debugging and simplification findings explain the same mismatch. They
are not independent confirmations. No live signal-to-noise ratio, reviewer
agreement, confidence scores, timings or plugin benefit can be inferred.

## Verify the checkout

The manual inspection started and ended with clean Git status, the same
feature commit and the same local main (`51291a9`). For a future run, compare
the output below before and after **each** command. Require a clean start.
Keep any output local, outside the checkout.

```bash
git symbolic-ref HEAD
git rev-parse HEAD refs/heads/main
git --no-optional-locks status --porcelain --untracked-files=all
```

A clean final status alone misses a new commit. These checks also cannot
detect transient writes, ignored files or pushes. Use a write-restricted
checkout with publishing disabled for the live review.

[issue]: https://github.com/vamseeachanta/assetutilities/issues/84
[source]: https://github.com/EveryInc/compound-engineering-plugin/tree/09391874b4be1a248bc7d627b0ebd5c29f0c886b/plugins/compound-engineering/skills
[review]: https://github.com/EveryInc/compound-engineering-plugin/blob/09391874b4be1a248bc7d627b0ebd5c29f0c886b/plugins/compound-engineering/skills/ce-code-review/SKILL.md#argument-parsing
[debug]: https://github.com/EveryInc/compound-engineering-plugin/blob/09391874b4be1a248bc7d627b0ebd5c29f0c886b/plugins/compound-engineering/skills/ce-debug/SKILL.md#11-reproduce-the-bug
[simplify]: https://github.com/EveryInc/compound-engineering-plugin/blob/09391874b4be1a248bc7d627b0ebd5c29f0c886b/plugins/compound-engineering/skills/ce-simplify-code/SKILL.md#step-3-fix-issues
[doc]: https://github.com/EveryInc/compound-engineering-plugin/blob/09391874b4be1a248bc7d627b0ebd5c29f0c886b/plugins/compound-engineering/skills/ce-doc-review/SKILL.md#phase-0-detect-mode
