- Add `modules.submittal_qc.check_register`: checks a transmittal register
  (DataFrame or list of dicts) against project rules for document-number
  naming, revision codes, missing mandatory metadata and overdue deliverables.
  Blank, NaN and NaT count as missing; NumPy integer revisions and pandas or
  NumPy dates are accepted. Second slice of #380.
