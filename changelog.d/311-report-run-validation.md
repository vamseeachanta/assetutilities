### Algorithm report run and disposition validation

- `workflow_api.report.render_report` rejects duplicate `run_id` entries, non-dict run
  entries, and non-dict `optional` sections with `OutputContractError` (an absent or `None`
  `optional` section stays valid), and `_publications`
  never treats `disposition="rejected"` records as eligible (refs #311).
