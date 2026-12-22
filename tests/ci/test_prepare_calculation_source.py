"""Reproduce a developer's first test run using a local, synthetic Git repo."""

import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/maintenance/prepare_calculation_source.py"
ACTION = Path(".github/actions/calculation-source/action.yml")


@pytest.fixture
def workspace(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    source = tmp_path / "shared checkout"
    source.mkdir()

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(source), *args], env=env, text=True
        ).strip()

    git("init", "-q")
    package = source / "src/digitalmodel"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("version = 'pinned'\n", encoding="utf-8")
    (source / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (source / "outside.txt").write_text("unrelated", encoding="utf-8")
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "fixture",
    )
    revision = git("rev-parse", "HEAD")
    (package / "__init__.py").write_text("local edits\n", encoding="utf-8")
    action = tmp_path / ACTION
    action.parent.mkdir(parents=True)
    config = yaml.safe_load((ROOT / ACTION).read_text(encoding="utf-8"))
    config["runs"]["steps"][0]["with"]["ref"] = revision
    action.write_text(yaml.safe_dump(config), encoding="utf-8")

    def prepare():
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(source)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )

    return prepare, action, source, revision


def test_prepare_pinned_sources_preserves_shared_checkout(tmp_path, workspace):
    prepare, _, source, revision = workspace
    result = prepare()
    assert result.returncode == 0, result.stderr
    assert revision in result.stdout
    output = tmp_path / ".cache/digitalmodel"
    assert (output / "pyproject.toml").is_file()
    assert (output / "REVISION").read_text().strip() == revision
    init = Path("src/digitalmodel/__init__.py")
    assert "pinned" in (output / init).read_text()
    assert "local edits" in (source / init).read_text()
    assert not (output / "outside.txt").exists()
    assert not (output / ".git").exists()
    (output / init).write_text("keep", encoding="utf-8")
    assert prepare().returncode != 0
    assert (output / init).read_text() == "keep"


@pytest.mark.parametrize("ref", ["main", "f" * 40])
def test_invalid_or_unavailable_pin_leaves_no_cache(tmp_path, workspace, ref):
    prepare, action, _, revision = workspace
    action.write_text(action.read_text().replace(revision, ref), encoding="utf-8")
    result = prepare()
    assert result.returncode != 0
    assert "digitalmodel" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / ".cache/digitalmodel").exists()
