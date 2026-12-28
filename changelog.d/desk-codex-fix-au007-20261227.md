### Database statistics and file integrity

- Preserve integer upsert keys, include the final timeline interval and align measurements by time. Extreme events rank observed numeric values and qualify colliding names by table.
- Require complete timestamps for extreme events. Count repeated readings once and report conflicting primary readings or conflicting related readings on selected intervals.
- Read complete ZIP members and reject duplicate ZIP, load case and split destinations before writing. Replace concatenations only after successful copying and resolve relative output directories from the analysis root.
- Require text case labels. Only an empty string omits a label. Accept whole line numbers from keyword transforms and reject fractional or out-of-range split bounds before saving the split.
