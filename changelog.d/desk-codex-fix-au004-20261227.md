- Validate the input and overrides separately before creating output folders.
  Each can name a registered runner with `basename` or `meta.basename`. The
  names must agree within each source. Omit `meta` or supply a mapping.
  A valid override wins. Saved YAML keeps the selected spelling, including
  `yml_utilities`, so it can be run again.
- Ship YAML defaults the file scanner can read and accept plain file-management
  mappings. Reject invalid paths and non-boolean engine switches before setup.
- Keep local registry settings, distinguish numbered slash commands and
  reject duplicate command declarations.
- Keep fatigue damage at the failure threshold and preserve NumPy bid decimals.
  Reject non-finite range bounds, missing bid mappings, durations and non-string item codes.
