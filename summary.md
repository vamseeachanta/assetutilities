assetutilities is ready to release as 0.2.2, the first version without the yanked `wkhtmltopdf`. digitalmodel's pin can only move after that PR merges and `v0.2.2` is tagged.
I tested it locally: with digitalmodel pointed at this branch, its lock drops `wkhtmltopdf`, `uv sync --frozen` succeeds, and `make fast-check` passes (577 tests).

| Step | State |
|---|---|
| Remove the dependency at the source | Already on main through #303 (#278). v0.2.1, the tag both consumers pin, still declares `wkhtmltopdf>=0.2,<1.0` |
| Bump the version (this branch) | 0.2.2 in all five places `docs/releasing.md` lists. Changelog fragment and `tests/hygiene/test_release_metadata.py` added |
| assetutilities fast check | `bash scripts/ci/fast_check.sh`: 5534 passed, 8 skipped, hygiene and structure passed |
| Tag `v0.2.2` on the merge commit | Not done: needs push rights (`docs/releasing.md` step 3) |
| digitalmodel PR | Not opened: this job has no digitalmodel branch, and the tag does not exist yet |

Why 0.2.2 and not 0.3.0: at 0.3.0, `tests/unit/test_no_steel_grade_literals.py` requires deleting `constants/_legacy_steel_grades.py`, because that is its `REMOVAL_VERSION`. This task forbids that deletion. Semantic versioning would normally use 0.3.0, because main has behaviour changes since 0.2.0.

I did not fold the changelog (`changelog_fragments.py fold`), because folding deletes the 25 fragment files and this task allows no deletions. At release, run `fold --version 0.2.2` with the tag.

How I tested digitalmodel: a throwaway worktree of main a52f0ca2f, with `[tool.uv.sources]` pointed at this branch.
- `uv lock --upgrade-package assetutilities` makes three changes: assetutilities 0.2.0 → 0.2.2, `wkhtmltopdf` removed, and deepdiff 7.0.1 → 8.6.2 (assetutilities main requires `>=8.6.2`).
- `uv sync --frozen` then succeeds.
- `make fast-check FAST_GATE_AU='assetutilities @ file://…'` passes: 385 + 192 tests, and the 3 generated pages rebuild.
- No engineering numbers changed in either repo.

Follow-up digitalmodel PR, once `v0.2.2` is tagged:
- In `pyproject.toml`, change the source to `tag = "v0.2.2"` and update the comment above it.
- In `Makefile`, set `FAST_GATE_AU ?= …@v0.2.2`.
- Check `.claude/quality-gates.yaml` for the overlay tag.
- Run `uv lock --upgrade-package assetutilities`, then `make fast-check`.
- worldenergydata also pins v0.2.1 and needs the same change.

Notes for workers:
- The digitalmodel lock at v0.2.1 still passes `uv lock --check` and only warns that `wkhtmltopdf==0.2` is yanked. The failures come from fresh resolutions, such as the `--with assetutilities@v0.2.1` overlays.
- The assetutilities fast check fails in two cases that have nothing to do with this change:
  - Without `.cache/digitalmodel` it fails, because the #347 functions moved there. CI checks out digitalmodel bbcc387.
  - When `TMPDIR` is reached through the `/home/undi/ws` symlink instead of `/mnt/bulk`, 18 path tests fail.
- The fleet `activate` script exports `UV_PROJECT_ENVIRONMENT` and `PYTHONPATH`. Unset them before running digitalmodel's make targets.
