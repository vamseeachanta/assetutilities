# Changelog fragments

Do not edit `CHANGELOG.md` in a pull request. Add one file here instead:
`changelog.d/<issue>-<short-name>.md` (the branch name when there is no issue), for example
`changelog.d/290-sn-curve-helper.md`. Each pull request writes its own file, so two open pull
requests never conflict over the changelog.

A fragment holds the entry exactly as it will read under `## [Unreleased]`: an optional
`### Title` line, as the existing entries have, then one or more Markdown list items. No other headings.

```markdown
### Drilling riser integrity: invalid inputs are refused

- `calculations.drilling_riser_integrity` raises `ValueError` naming the argument for
  negative or non-finite cycle counts (#274).
```

`python scripts/release/changelog_fragments.py check` validates the fragments; every pull request
runs the same check (`tests/hygiene/test_changelog_fragments.py`, part of the always-on PR set).
At release, `python scripts/release/changelog_fragments.py fold --version X.Y.Z --date YYYY-MM-DD`
moves the fragments, sorted by file name, and the entries under `[Unreleased]` into a new
`## [X.Y.Z] - date` section and deletes the fragment files (see `docs/releasing.md`).
Without `--version` it folds them into `[Unreleased]`; `--dry-run` prints the result and changes nothing.
