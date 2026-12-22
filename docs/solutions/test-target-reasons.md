# When the test list is right but its explanation is missing

Run the diagnostic with one suspect path and a negative control.

```bash
python scripts/diagnostics/explain_test_targets.py \
  tests/evaluation/test_compound_trial.py docs/guide.md
```

The test belongs to `tests/evaluation` and should say `test-suite`. The
guide should say `unclassified` with scope `skip`. Both rows can still
include smoke tests.

## Trace the mismatch

Compare each row's selection with the rules in
`scripts/ci/select_test_targets.py`. If the targets agree with the rules,
check `_reason` in `scripts/diagnostics/explain_test_targets.py` before
changing the selector. It previously missed prefix contracts, root tests
and suites outside the module tree.

Use the single-path scope to determine whether a suite qualifies. An empty
directory can be skipped. A suite in the smoke set can qualify without
adding a target. A full run for another changed file can mask both cases
in the aggregate. Keep examples of these cases in
`tests/devtools/test_test_target_explain.py`.

## Review of the manual run

The [plan](../plans/2026-12-22-test-target-reasons-plan.md) separated
explanation from selection. That made a direct before/after comparison
possible. Four regression cases failed before the change. Afterward the
diagnostic and selector tests passed, and the JSON comparison preserved
target order, duplicate inputs and scopes. A separate scan found no tracked
path with scope `modules` and reason `unclassified`.

The work stayed on a feature branch. The author reviewed the changes
without applying automated edits. There was no live plugin run, comparison
with plugin-generated code or independent review. The next new selection
rule provides a way to test whether this procedure helps a second developer.
