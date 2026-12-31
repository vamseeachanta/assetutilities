- Add `modules.submittal_qc.build_report`, `report_json`, `report_markdown` and
  `write_report`: one JSON and Markdown report of the register and
  cross-reference findings, with counts per check. Each finding value is checked
  again on output; booleans, dates, masked entries, non-printable text and
  unknown checks are refused. Fourth slice of #380.
