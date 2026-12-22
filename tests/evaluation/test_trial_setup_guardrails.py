# ABOUTME: Regression guardrails for non-intrusive Compound Engineering setup (#82).
# ABOUTME: Verifies user-scoped install boundaries and .gitignore coverage without installing.

"""Verify repository-level setup guardrails for issue #82 without installing a plugin."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def test_gitignore_covers_setup_outputs_and_exposes_trial_and_local_plugin_paths(
    tmp_path,
):
    """Ignore generated local settings while keeping trial docs and .claude/plugins visible."""
    env = _clean_git_env(isolated_config=True)
    subprocess.run(
        ["git", "init", "-q", "--template="],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    (tmp_path / ".gitignore").write_bytes(
        (REPO_ROOT / ".gitignore").read_bytes()
    )
    candidates = [
        b".compound-engineering/config.local.yaml",
        b".compound-engineering/extra.local.yaml",
        b".compound-engineering/config.local.example.yaml",
        b".compound-engineering/shared.yaml",
        b".claude/plugins/compound-engineering/plugin.json",
        b"CONCEPTS.md",
        b"docs/plans/trial.md",
        b"docs/solutions/trial.md",
        b"examples/compound-engineering/deferred-trial.json",
    ]
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        input=b"\n".join(candidates) + b"\n",
        cwd=tmp_path,
        env=env,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        b".compound-engineering/config.local.yaml",
        b".compound-engineering/extra.local.yaml",
        b".compound-engineering/config.local.example.yaml",
    ]
