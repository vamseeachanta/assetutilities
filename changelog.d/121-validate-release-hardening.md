### Release validator archive and path hardening

- `scripts/release/validate_release.py` rejects symlinked output paths (including dangling
  links), whitespace-padded or path-like versions, non-PEP-508 `project.name` values,
  non-regular wheel `METADATA` entries, and extra or aliased root `PKG-INFO` entries in
  source archives (refs #121).
