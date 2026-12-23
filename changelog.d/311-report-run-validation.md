- `workflow_api.report.render_report` now raises `OutputContractError` for non-dict runs,
  missing, blank, non-string or duplicate run IDs, and non-dict `optional` values other
  than `None`. An omitted `optional`, `None` and `{}` remain valid. Previously, some
  malformed runs were silently skipped or rendered, and others raised `AttributeError` or
  `TypeError`. Ledger records with `disposition="rejected"` are never eligible
  (refs #311, #383).
