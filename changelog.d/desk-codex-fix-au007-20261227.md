### Database statistics and file integrity

- Preserve integer upsert keys, include the final timeline interval and align measurements by time. Extreme events rank observed numeric values and qualify colliding names by table.
- Require complete year-first dates for interval bounds. Treat NaN text as missing regardless of case and surrounding whitespace. Aligned reports collapse repeated observations and reject conflicts. Extreme events check related conflicts only for selected intervals.
- Skip PDFs and unreadable ZIP members. Read complete tables and reject duplicate ZIP, load case and split destinations before writing. Replace concatenations only after successful copying, preserve file permissions and resolve relative output directories from the analysis root.
- Reject empty case definitions and file groups. Protect split inputs from overlapping output paths, including symbolic and hard links. Require text case labels. Only an empty string omits a label. Accept whole line numbers from keyword transforms and reject fractional or out-of-range split bounds before saving the split.
