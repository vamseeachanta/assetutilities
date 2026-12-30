### Database statistics and file integrity

- Preserve integer upsert keys, include the final timeline interval and align measurements by time. Extreme events rank observed numeric values and qualify colliding names by table.
- Require complete year-first dates for interval bounds. Treat NaN text as missing regardless of case and surrounding whitespace. Aligned reports collapse repeated observations and reject conflicts. Extreme events check related conflicts only for selected intervals.
- Read complete ZIP tables and skip PDFs and unreadable members. Reject duplicate destinations within an archive before extraction, including existing hard links.
- Require nonempty case definitions and file groups with text labels. Only an empty string omits a label. Check all case paths before writing. Reject duplicate outputs and paths used as inputs by another case. A case can still replace its own input after copying succeeds.
- Preserve concatenation permissions and resolve relative output directories from the analysis root.
- Reject overlapping split destinations and any that would overwrite a split input, including symbolic and hard links. Accept whole line numbers from keyword transforms. A keyword end before line one returns an empty read. Empty, fractional and out-of-range splits cannot replace an output.
