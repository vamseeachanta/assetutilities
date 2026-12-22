# Explain every selected test target

The [manual review](../evaluations/advisory-review.md) found paths that
select tests but have no explanation. Use this as the bounded task for
[#85](https://github.com/vamseeachanta/assetutilities/issues/85).
This is a manual run through the plan, implementation, review and solution
steps. It does not measure the plugin.

1. In `tests/devtools/test_test_target_explain.py`, demonstrate the mismatch
   for a prefix contract, a top-level test, and a suite outside
   `tests/modules`. Check an empty suite and an always-on suite too.
2. In `scripts/diagnostics/explain_test_targets.py`, reuse the selector's
   route tables and each path's selection. A directory name alone cannot
   establish that a suite exists. Do not change CI policy or scan it twice.
3. Compare aggregate and single-path target lists before and after on the
   same checkout. Preserve ordering, duplicate inputs and the existing
   skip explanation for ordinary documents. Run the diagnostic tests and
   `tests/ci/test_select_test_targets.py` together.
