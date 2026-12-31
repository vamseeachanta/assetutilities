# Changelog fragments

Do not edit `CHANGELOG.md` in a pull request. Add one file here instead:
`changelog.d/<issue>-<short-name>.md`, for example `changelog.d/290-sn-curve-helper.md`.
Keep fragments directly in `changelog.d`. Without an issue, use the branch name with
each slash replaced by a hyphen. For example, `pump/update` becomes `pump-update.md`.

Save the fragment as UTF-8. Both commands treat LF, CRLF and CR as line endings.
Start with an optional `### Title` line followed by one or more `- ` list items.
The check rejects extra headings at any indentation, including inside lists, block quotes
and code blocks. Even a single `-` can underline a quoted paragraph to make a heading.
A `#` comment in a code block counts as a heading. Issue references such as `#310` are fine.
A line holding a nonbreaking space is not blank, so a `-` or `=` line after it is an underline.
HTML heading tags `<h1>` to `<h6>`, opening or closing, are refused anywhere, the title line included.

```markdown
### Drilling riser integrity: invalid inputs are refused

- `calculations.drilling_riser_integrity` raises `ValueError` naming the argument for
  negative or non-finite inputs (#274), with one exception. Below the fatigue limit,
  `annual_fatigue_damage` accepts positive infinity for `N_f`. That block adds `0.0` damage.
```

`python scripts/release/changelog_fragments.py check` validates the fragments; every pull request
runs the same check (`tests/hygiene/test_changelog_fragments.py`, part of the always-on PR set).
At release, `python scripts/release/changelog_fragments.py fold --version X.Y.Z --date YYYY-MM-DD`
moves the fragments, sorted by file name, and the entries under `[Unreleased]` into a new
`## [X.Y.Z] - date` section and deletes the fragment files (see `docs/releasing.md`).
Without `--version` it folds them into `[Unreleased]`; `--dry-run` prints the result and changes nothing.
