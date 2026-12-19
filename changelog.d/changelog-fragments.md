### Changelog: one fragment file per pull request

- A pull request adds `changelog.d/<issue>-<short-name>.md` instead of editing `CHANGELOG.md`, so a
  merge no longer puts the other open pull requests in conflict. `scripts/release/changelog_fragments.py fold`
  moves the fragments into `CHANGELOG.md` at release; `check` validates them on every pull request
  (`tests/hygiene/test_changelog_fragments.py`).
