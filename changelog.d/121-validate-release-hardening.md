### Release validator archive and path hardening

- `scripts/release/validate_release.py` rejects symlinked output paths (including dangling
  links), whitespace-padded or path-like versions, non-PEP-508 `project.name` values,
  non-regular or colliding wheel `METADATA` entries, and extra, aliased, or colliding root
  `PKG-INFO` entries under POSIX and Windows path/case rules (refs #121).
