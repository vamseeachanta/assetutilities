- `modules.submittal_qc.check_register` follow-up to #396: a DataFrame with a repeated
  checked column now raises `ValueError` naming it (pandas kept only the last value);
  ISO 8601 due-date text is validated in full before conversion, so `2026-12-15X08:00`
  and offset minutes above 59 are `bad_date`, and ordinal (`2026-334`) and week dates
  are read; boolean revisions are text `True`/`False`, not the digits 1 and 0.
