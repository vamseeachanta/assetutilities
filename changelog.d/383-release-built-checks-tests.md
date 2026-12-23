- Tests cover the `--built` checks in `scripts/release/validate_release.py`: wheel and
  sdist presence, stray or symlinked output entries, normalized names, wheel `METADATA` and
  sdist `PKG-INFO` selection and contents, and the CLI exit code for a corrupt wheel (refs #383).
