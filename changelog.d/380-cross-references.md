- Add `modules.submittal_qc.check_cross_references`: checks drawing-to-datasheet
  links (DataFrame or list of dicts) against the document register and reports
  blank link ends, unknown sources and broken references. NumPy integer and
  whole-float document numbers match their text; booleans, dates, durations,
  masked entries and other types are refused. Third slice of #380.
