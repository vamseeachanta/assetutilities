- `modules.submittal_qc.build_report` now takes the `check_register` findings for
  document numbers with an inner NBSP, tab, newline or zero-width space, instead of
  raising: the dict and JSON keep the text, and the Markdown writes it as escapes
  such as `\xa0`. Errors now name the finding position and its `row`
  (`register finding 0 (row 1)['document']`). Follow-up to #410.
