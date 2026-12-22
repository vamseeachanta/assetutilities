"""Verify the initial Compound Engineering trial checkout without changing Git state."""

import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys

BRANCH = "refs/heads/trial/compound-engineering"
LOCAL = ".compound-engineering/config.local.yaml"
ARTIFACTS = ("docs/plans/trial.md", "docs/solutions/trial.md", "CONCEPTS.md")


def git(repo, *args):
    result = subprocess.run(
        ["git", "--no-optional-locks", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    )
    if result.returncode and not (args[0] == "check-ignore" and result.returncode == 1):
        raise ValueError("Git could not verify the trial checkout")
    return result.stdout.rstrip("\r\n")


def check(primary, trial):
    """Return the common starting commit. Never read local configuration contents."""
    if trial == primary or trial.parent != primary.parent:
        raise ValueError("use a separate sibling worktree")
    for root in (primary, trial):
        if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
            raise ValueError("run from the worktree root")
    common = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    common_dir = Path(git(primary, *common)).resolve()
    if Path(git(primary, "rev-parse", "--absolute-git-dir")).resolve() != common_dir:
        raise ValueError("supply the primary checkout as the first argument")
    if Path(git(trial, *common)).resolve() != common_dir:
        raise ValueError("trial must be linked to the primary repository")
    if git(trial, "symbolic-ref", "--quiet", "HEAD") != BRANCH:
        raise ValueError("expected the trial/compound-engineering branch")
    start = git(primary, "rev-parse", "--verify", "refs/heads/main")
    if git(trial, "rev-parse", "HEAD") != start:
        raise ValueError("trial must start at the main commit")
    if git(trial, "ls-files", "--", LOCAL):
        raise ValueError("local configuration is tracked")
    # Git status hides ignored links. Writing through one during setup
    # could change the primary checkout even when the trial looks clean.
    try:
        settings = (trial / LOCAL).lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(settings.st_mode) or settings.st_nlink != 1:
            raise ValueError("local configuration must be a separate regular file")
    ignored = git(trial, "check-ignore", "--no-index", "--", LOCAL, *ARTIFACTS)
    if ignored != LOCAL:
        raise ValueError("ignore local configuration and keep trial documents visible")
    if git(trial, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("trial checkout contains changes")
    return start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("primary", type=Path, help="primary checkout root")
    args = parser.parse_args()
    try:
        start = check(args.primary.resolve(), Path.cwd().resolve())
    except OSError:
        print("Cannot inspect Git or worktree paths", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Verified clean trial worktree at {start}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
