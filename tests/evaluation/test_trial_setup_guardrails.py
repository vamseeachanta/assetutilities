# ABOUTME: Regression guardrails for non-intrusive Compound Engineering setup (#82).
# ABOUTME: Verifies user-scoped install boundaries and .gitignore coverage without installing.

"""Verify repository-level setup guardrails for issue #82 without installing a plugin."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path, PurePosixPath

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

SETUP_IGNORE_CANDIDATES = (
    ".compound-engineering/config.local.yaml",
    ".compound-engineering/extra.local.yaml",
    ".compound-engineering/config.local.example.yaml",
    ".compound-engineering/shared.yaml",
    ".claude/plugins/compound-engineering/plugin.json",
    "CONCEPTS.md",
    "docs/plans/trial.md",
    "docs/solutions/trial.md",
    "examples/compound-engineering/deferred-trial.json",
)
EXPECTED_IGNORED_SETUP_PATHS = [
    b".compound-engineering/config.local.yaml",
    b".compound-engineering/extra.local.yaml",
    b".compound-engineering/config.local.example.yaml",
]


ISOLATED_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "core.excludesFile",
    "GIT_CONFIG_VALUE_0": os.devnull,
}


def _clean_git_env(*, isolated_config: bool = False) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    if isolated_config:
        # Git reads the user's default ignore file ($XDG_CONFIG_HOME/git/ignore or
        # ~/.config/git/ignore) even without global config, so point
        # core.excludesFile at an empty file to keep personal rules out.
        env.update(ISOLATED_GIT_ENV)
    return env


def _read_regular_file(repo_root: Path, rel: str) -> bytes | None:
    """Read repo-relative regular file bytes without traversing any symlinks."""
    parts = PurePosixPath(rel).parts
    if not parts:
        return None
    current = repo_root
    for part in parts[:-1]:
        current = current / part
        try:
            info = current.lstat()
        except OSError:
            return None
        if not stat.S_ISDIR(info.st_mode):
            return None
    source = current / parts[-1]
    try:
        info = source.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(source, flags)
    except OSError:
        return None
    try:
        open_info = os.fstat(fd)
        if not stat.S_ISREG(open_info.st_mode):
            return None
        with os.fdopen(fd, "rb") as stream:
            fd = -1
            return stream.read()
    finally:
        if fd >= 0:
            os.close(fd)


def _iter_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _iter_strings(key)
            yield from _iter_strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_strings(item)


def test_no_compound_engineering_files_are_tracked():
    """Generated local setup files must never be committed to the repository."""
    result = subprocess.run(
        ["git", "ls-files", "--", ".compound-engineering"],
        cwd=REPO_ROOT,
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.splitlines() == []


def test_repo_claude_config_keeps_plugin_install_user_scoped():
    """Issue #82 requires user-scoped install (~/.claude/plugins/), not repo .claude/."""
    tracked_plugins = subprocess.run(
        ["git", "ls-files", "--", ".claude/plugins"],
        cwd=REPO_ROOT,
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert tracked_plugins.stdout.splitlines() == []

    settings_path = REPO_ROOT / ".claude/settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    assert isinstance(settings, dict)
    for text in _iter_strings(settings):
        assert "compound-engineering" not in text.lower()


def _ancestor_gitignore_paths(candidates: tuple[str, ...]) -> list[str]:
    """Return every .gitignore path from repo root down to each candidate's parent."""
    paths: set[str] = set()
    for candidate in candidates:
        for parent in PurePosixPath(candidate).parents:
            rel = (
                ".gitignore"
                if parent == PurePosixPath(".")
                else f"{parent.as_posix()}/.gitignore"
            )
            paths.add(rel)
    return sorted(paths)


def _check_tracked_ignores(
    repo_root: Path, isolated_dir: Path, candidates: tuple[str, ...]
) -> list[bytes]:
    """Evaluate tracked regular .gitignore files along candidate paths in an isolated repo.

    Fails on any tracked symlink-mode (120000) ancestor .gitignore.
    """
    tracked = subprocess.run(
        ["git", "ls-files", "-s", "-z", "--", *_ancestor_gitignore_paths(candidates)],
        cwd=repo_root,
        env=_clean_git_env(),
        capture_output=True,
        check=True,
    )
    env = _clean_git_env(isolated_config=True)
    isolated_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-q", "--template="],
        cwd=isolated_dir,
        env=env,
        check=True,
    )
    seen: set[str] = set()
    for entry in tracked.stdout.split(b"\0"):
        if not entry:
            continue
        header, sep, raw_rel = entry.partition(b"\t")
        assert sep == b"\t", f"unexpected git ls-files -s entry: {entry!r}"
        parts = header.split(b" ")
        rel = raw_rel.decode("utf-8")
        # A 120000 entry is a link on symlink checkouts but a plain file whose
        # link text Git reads as rules when core.symlinks=false, so reject it.
        assert not parts or parts[0] != b"120000", (
            f"tracked symlink-mode .gitignore {rel!r} has checkout-dependent rules"
        )
        if not parts or parts[0] not in {b"100644", b"100755"}:
            continue
        if rel in seen:
            continue
        seen.add(rel)
        content = _read_regular_file(repo_root, rel)
        if content is not None:
            target = isolated_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        input=b"\n".join(c.encode("utf-8") for c in candidates) + b"\n",
        cwd=isolated_dir,
        env=env,
        capture_output=True,
        check=False,
    )
    assert result.returncode in {0, 1}, result.stderr.decode("utf-8", "replace")
    return result.stdout.splitlines()


def test_gitignore_covers_setup_outputs_and_exposes_trial_and_local_plugin_paths(
    tmp_path,
):
    """Ignore generated local settings while keeping trial docs and .claude/plugins visible."""
    ignored = _check_tracked_ignores(
        REPO_ROOT, tmp_path / "isolated", SETUP_IGNORE_CANDIDATES
    )
    assert ignored == EXPECTED_IGNORED_SETUP_PATHS


def test_nested_tracked_gitignore_hiding_local_plugin_is_caught(tmp_path):
    """Nested tracked .gitignore rules along candidate paths must not escape the guardrail."""
    env = _clean_git_env(isolated_config=True)
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    subprocess.run(
        ["git", "init", "-q", "--template="],
        cwd=fixture,
        env=env,
        check=True,
    )
    root_gitignore = _read_regular_file(REPO_ROOT, ".gitignore")
    assert root_gitignore is not None, "root .gitignore must be a regular file"
    (fixture / ".gitignore").write_bytes(root_gitignore)
    subprocess.run(["git", "add", ".gitignore"], cwd=fixture, env=env, check=True)
    assert (
        _check_tracked_ignores(
            fixture, tmp_path / "isolated_before", SETUP_IGNORE_CANDIDATES
        )
        == EXPECTED_IGNORED_SETUP_PATHS
    )

    nested_ignore = fixture / ".claude" / ".gitignore"
    nested_ignore.parent.mkdir(parents=True, exist_ok=True)
    nested_ignore.write_text("plugins/\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", ".claude/.gitignore"],
        cwd=fixture,
        env=env,
        check=True,
    )
    ignored = _check_tracked_ignores(
        fixture, tmp_path / "isolated_after", SETUP_IGNORE_CANDIDATES
    )
    assert b".claude/plugins/compound-engineering/plugin.json" in ignored
    assert ignored != EXPECTED_IGNORED_SETUP_PATHS


def test_fixture_git_commands_ignore_caller_git_environment(tmp_path, monkeypatch):
    """Fixture Git commands must never read or write a caller's repository env vars."""
    caller_index = tmp_path / "caller-index"
    repo_vars = {
        "GIT_INDEX_FILE": str(caller_index),
        "GIT_OBJECT_DIRECTORY": str(tmp_path / "caller-objects"),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(tmp_path / "caller-alt-objects"),
        "GIT_DIR": str(tmp_path / "caller-git-dir"),
        "GIT_WORK_TREE": str(tmp_path / "caller-work-tree"),
        "GIT_COMMON_DIR": str(tmp_path / "caller-common-dir"),
        "GIT_CONFIG_PARAMETERS": "'core.excludesFile=/nonexistent'",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.excludesFile",
        "GIT_CONFIG_VALUE_0": "/nonexistent",
        "GIT_PREFIX": "nested/",
    }
    for key, value in repo_vars.items():
        monkeypatch.setenv(key, value)

    for isolated in (False, True):
        cleaned = _clean_git_env(isolated_config=isolated)
        for key in repo_vars:
            expected = ISOLATED_GIT_ENV.get(key) if isolated else None
            assert cleaned.get(key) == expected, (
                f"{key} leaked when isolated_config={isolated}"
            )

    run_dir = tmp_path / "nested_run"
    run_dir.mkdir()
    test_nested_tracked_gitignore_hiding_local_plugin_is_caught(run_dir)
    assert not caller_index.exists()


def test_symlinked_gitignore_is_rejected_or_skipped_like_git(tmp_path):
    """Tracked symlink .gitignore entries fail; an on-disk link is not followed."""
    env = _clean_git_env(isolated_config=True)
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    subprocess.run(
        ["git", "init", "-q", "--template="],
        cwd=fixture,
        env=env,
        check=True,
    )
    rules = _read_regular_file(REPO_ROOT, ".gitignore")
    assert rules is not None, "root .gitignore must be a regular file"
    (fixture / "ignore.rules").write_bytes(rules)
    try:
        (fixture / ".gitignore").symlink_to("ignore.rules")
    except OSError:
        pytest.skip("symbolic links are not available in this environment")
    subprocess.run(
        ["git", "add", "ignore.rules", ".gitignore"],
        cwd=fixture,
        env=env,
        check=True,
    )
    with pytest.raises(AssertionError, match="symlink-mode"):
        _check_tracked_ignores(
            fixture, tmp_path / "isolated_symlink", SETUP_IGNORE_CANDIDATES
        )

    # Also verify a tracked regular .gitignore replaced by an unstaged symlink on disk.
    unstaged_fixture = tmp_path / "unstaged_fixture"
    unstaged_fixture.mkdir()
    subprocess.run(
        ["git", "init", "-q", "--template="],
        cwd=unstaged_fixture,
        env=env,
        check=True,
    )
    (unstaged_fixture / "ignore.rules").write_bytes(rules)
    (unstaged_fixture / ".gitignore").write_bytes(rules)
    subprocess.run(
        ["git", "add", "ignore.rules", ".gitignore"],
        cwd=unstaged_fixture,
        env=env,
        check=True,
    )
    (unstaged_fixture / ".gitignore").unlink()
    (unstaged_fixture / ".gitignore").symlink_to("ignore.rules")

    copied = _check_tracked_ignores(
        unstaged_fixture,
        tmp_path / "isolated_unstaged_symlink",
        SETUP_IGNORE_CANDIDATES,
    )
    assert copied == []
    assert copied == _direct_check_ignore(unstaged_fixture, SETUP_IGNORE_CANDIDATES)


def _direct_check_ignore(repo: Path, candidates: tuple[str, ...]) -> list[bytes]:
    """Ask Git itself which candidates the checkout ignores (isolated config)."""
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        input=b"\n".join(c.encode("utf-8") for c in candidates) + b"\n",
        cwd=repo,
        env=_clean_git_env(isolated_config=True),
        capture_output=True,
        check=False,
    )
    assert result.returncode in {0, 1}, result.stderr.decode("utf-8", "replace")
    return result.stdout.splitlines()


def test_helper_matches_direct_git_for_regular_nested_gitignore(tmp_path):
    """The copied-rules helper must agree with Git run directly on the checkout."""
    env = _clean_git_env(isolated_config=True)
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    subprocess.run(["git", "init", "-q", "--template="], cwd=fixture, env=env, check=True)
    root_gitignore = _read_regular_file(REPO_ROOT, ".gitignore")
    assert root_gitignore is not None, "root .gitignore must be a regular file"
    (fixture / ".gitignore").write_bytes(root_gitignore)
    (fixture / ".claude").mkdir()
    (fixture / ".claude" / ".gitignore").write_bytes(b"plugins/\n")
    subprocess.run(
        ["git", "add", ".gitignore", ".claude/.gitignore"],
        cwd=fixture,
        env=env,
        check=True,
    )
    direct = _direct_check_ignore(fixture, SETUP_IGNORE_CANDIDATES)
    copied = _check_tracked_ignores(
        fixture, tmp_path / "isolated", SETUP_IGNORE_CANDIDATES
    )
    assert copied == direct
    assert b".claude/plugins/compound-engineering/plugin.json" in copied


def test_symlink_mode_gitignore_on_plain_file_checkout_is_rejected(tmp_path):
    """core.symlinks=false checks a 120000 entry out as a plain file Git reads as rules.

    The guardrail cannot know which representation a checkout uses, so a tracked
    symlink-mode ancestor .gitignore must fail the guardrail outright.
    """
    env = _clean_git_env(isolated_config=True)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--template="], cwd=repo, env=env, check=True)
    subprocess.run(
        ["git", "config", "core.symlinks", "false"], cwd=repo, env=env, check=True
    )
    root_gitignore = _read_regular_file(REPO_ROOT, ".gitignore")
    assert root_gitignore is not None, "root .gitignore must be a regular file"
    (repo / ".gitignore").write_bytes(root_gitignore)
    subprocess.run(["git", "add", ".gitignore"], cwd=repo, env=env, check=True)
    blob = subprocess.check_output(
        ["git", "hash-object", "-w", "--stdin"],
        input=b"plugins/",
        cwd=repo,
        env=env,
    ).strip()
    subprocess.run(
        [
            "git",
            "update-index",
            "--add",
            "--cacheinfo",
            "120000",
            blob.decode("ascii"),
            ".claude/.gitignore",
        ],
        cwd=repo,
        env=env,
        check=True,
    )
    subprocess.run(
        ["git", "checkout-index", "--", ".claude/.gitignore"],
        cwd=repo,
        env=env,
        check=True,
    )
    # Git itself reads the plain-file link text as a pattern and hides the plugin.
    direct = _direct_check_ignore(repo, SETUP_IGNORE_CANDIDATES)
    assert b".claude/plugins/compound-engineering/plugin.json" in direct
    assert direct != EXPECTED_IGNORED_SETUP_PATHS

    with pytest.raises(AssertionError, match="symlink-mode"):
        _check_tracked_ignores(repo, tmp_path / "isolated", SETUP_IGNORE_CANDIDATES)


def test_personal_ignore_file_does_not_change_guardrail(tmp_path, monkeypatch):
    """A user's default Git ignore file must not supply a missing guardrail match."""
    xdg = tmp_path / "xdg"
    personal = xdg / "git" / "ignore"
    personal.parent.mkdir(parents=True)
    # The personal file also ignores .gitignore, so fixture adds must be isolated too.
    personal.write_bytes(b"/.compound-engineering/config.local.example.yaml\n/.gitignore\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    env = _clean_git_env(isolated_config=True)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "--template="], cwd=repo, env=env, check=True)
    (repo / ".gitignore").write_bytes(b".compound-engineering/*.local.yaml\n")
    subprocess.run(["git", "add", ".gitignore"], cwd=repo, env=env, check=True)
    two = EXPECTED_IGNORED_SETUP_PATHS[:2]

    # Control: without isolation Git applies the personal rule (2 + 1 = 3 matches).
    leaky = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        input=b"\n".join(c.encode("utf-8") for c in SETUP_IGNORE_CANDIDATES) + b"\n",
        cwd=repo,
        env=_clean_git_env(),
        capture_output=True,
        check=False,
    )
    assert leaky.stdout.splitlines() == EXPECTED_IGNORED_SETUP_PATHS

    with_rule = _check_tracked_ignores(repo, tmp_path / "with", SETUP_IGNORE_CANDIDATES)
    direct_with_rule = _direct_check_ignore(repo, SETUP_IGNORE_CANDIDATES)
    personal.write_bytes(b"")
    without_rule = _check_tracked_ignores(
        repo, tmp_path / "without", SETUP_IGNORE_CANDIDATES
    )
    direct_without_rule = _direct_check_ignore(repo, SETUP_IGNORE_CANDIDATES)
    assert with_rule == without_rule == two
    assert direct_with_rule == direct_without_rule == two
