### Release validator archive and path hardening

- `scripts/release/validate_release.py` rejects symlinked output paths (including dangling
  links), whitespace-padded or path-like versions, non-PEP-508 `project.name` values,
  non-regular or colliding wheel `METADATA` entries, and source archives with any link,
  any member outside `{name}-{version}/`, any unusual path segment, or more than one
  case-insensitive match for the root `PKG-INFO`. Members that would make the root
  `PKG-INFO` or the wheel `METADATA` a directory, or the wheel `.dist-info` parent a
  file, are also rejected, as is any rooted (including UNC) or drive-qualified wheel
  member (refs #121).
