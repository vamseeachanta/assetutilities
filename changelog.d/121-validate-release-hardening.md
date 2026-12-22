### Release validator archive and path hardening

- `scripts/release/validate_release.py` rejects symlinked output paths (including dangling
  links), whitespace-padded or path-like versions, non-PEP-508 `project.name` values,
  non-regular or colliding wheel `METADATA` entries, and source archives with any link,
  any member outside `{name}-{version}/`, any unusual path segment, or more than one
  case-insensitive match for the root `PKG-INFO` (refs #121).
