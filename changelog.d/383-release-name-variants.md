### Release check: case and trailing-dot name variants

- `scripts/release/validate_release.py --built` now rejects an sdist member that is a case or
  trailing-dot variant of the root `PKG-INFO` (such as `pkg-info`, `PKG-INFO.` or `PKG-\u0131NFO`)
  or sits under it (`PKG-INFO/notes.txt`), and a wheel member that is a trailing-dot or trailing-space
  variant of `METADATA` or its `.dist-info` folder. Windows drops trailing dots and spaces and
  Windows and macOS compare names without case, so these members could replace or block the checked
  metadata on extraction (#383).
