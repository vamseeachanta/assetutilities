"""Verify the initial Compound Engineering trial checkout without changing Git state."""

import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys

BRANCH = "refs/heads/trial/compound-engineering"
LOCAL_DIR = ".compound-engineering"
LOCAL = f"{LOCAL_DIR}/config.local.yaml"
LOCAL_EXAMPLE = f"{LOCAL_DIR}/config.local.example.yaml"
ARTIFACTS = ("docs/plans/trial.md", "docs/solutions/trial.md", "CONCEPTS.md")
_IO_REPARSE_TAG_MOUNT_POINT = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def _is_junction(path, info):
    """Return True when path or its lstat result is a Windows directory junction."""
    if hasattr(path, "is_junction") and path.is_junction():
        return True
    return getattr(info, "st_reparse_tag", 0) == _IO_REPARSE_TAG_MOUNT_POINT


def _check_local_dir(trial):
    """Ensure .compound-engineering (if present) holds only private regular files."""
    local_dir = trial / LOCAL_DIR
    try:
        dir_stat = local_dir.lstat()
    except FileNotFoundError:
        return
    if _is_junction(local_dir, dir_stat) or not stat.S_ISDIR(dir_stat.st_mode):
        raise ValueError("local configuration directory must be a separate directory")
    for entry in local_dir.iterdir():
        info = entry.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("local configuration must be a separate regular file")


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
    # Git status hides ignored links, and a symlinked directory can let setup
    # write into another checkout even before any file exists.
    _check_local_dir(trial)
    # Match case-insensitively so mixed-case tracked files committed on main
    # cannot alias lowercase local settings on case-insensitive volumes.
    if git(
        trial,
        "ls-files",
        "--",
        f":(icase){LOCAL}",
        f":(icase){LOCAL_DIR}/*.local.yaml",
        f":(icase){LOCAL_EXAMPLE}",
    ):
        raise ValueError("local configuration is tracked")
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
