# ABOUTME: Regression guardrails for non-intrusive Compound Engineering setup (#82).
# ABOUTME: Verifies user-scoped install boundaries and .gitignore coverage without installing.

"""Verify repository-level setup guardrails for issue #82 without installing a plugin."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path, PurePosixPath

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


def _clean_git_env(*, isolated_config: bool = False) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    if isolated_config:
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return env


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
    """Evaluate tracked .gitignore files along candidate paths in an isolated repo."""
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", *_ancestor_gitignore_paths(candidates)],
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
    for raw_rel in tracked.stdout.split(b"\0"):
        if not raw_rel:
            continue
        rel = raw_rel.decode("utf-8")
        source = repo_root / rel
        if source.is_file():
            target = isolated_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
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
    (fixture / ".gitignore").write_bytes((REPO_ROOT / ".gitignore").read_bytes())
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
