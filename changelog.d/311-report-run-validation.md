- `workflow_api.report.render_report` raises `OutputContractError` for a run entry that is
  not a dict, a missing or non-string `run_id`, a duplicate `run_id`, or `optional` sections
  that are not a dict (absent, `None` or empty `optional` stays valid). These used to raise
  `AttributeError` or render a run twice. Ledger records with `disposition="rejected"` are
  never eligible (refs #311, #383).
