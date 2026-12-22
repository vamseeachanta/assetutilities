### Release validator archive and path hardening

- `scripts/release/validate_release.py` rejects symlinked output paths (including dangling
  links), whitespace-padded or path-like versions, non-PEP-508 `project.name` values,
  symlinked wheel `METADATA` entries, and extra top-level `PKG-INFO` entries in source
  archives (refs #121).
