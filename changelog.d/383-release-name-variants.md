### Release check: case and trailing-dot name variants

- `scripts/release/validate_release.py --built` now rejects an sdist member that is a case or
  trailing-dot variant of the root `PKG-INFO` (such as `pkg-info` or `PKG-INFO.`) or sits under it
  (`PKG-INFO/notes.txt`), and a wheel member that is a trailing-dot or trailing-space variant of
  `METADATA` or its `.dist-info` folder. Windows drops trailing dots and spaces, and Windows and
  macOS compare names without case, so these members could replace or block the checked metadata on
  extraction (#383). The comparison also folds a dotless i (U+0131) to `I`; NTFS keeps such a name
  as a separate file, so refusing it is only a cautious extra.
- The check also rejects an NTFS stream name of root `PKG-INFO` or of `METADATA` (such as
  `PKG-INFO::$DATA`, which writes the main stream of `PKG-INFO`), and a wheel member with any
  character before a colon at index 1 (such as `1:name`), which Windows reads as a drive that
  extraction drops (#383, follow-up to #407).
