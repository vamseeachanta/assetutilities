- `--plugin-repo` must now be the repository root itself: a bare repo's
  subdirectory, the `.git` directory and a directory outside a configured
  `core.worktree` are rejected, where they used to pass with a ready report (#382).
