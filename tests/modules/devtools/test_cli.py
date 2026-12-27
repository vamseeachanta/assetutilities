"""Exercise the devtools entry point on disposable repositories."""

import json
import sys

import pytest

from assetutilities.devtools import cli, propagate_commands


COMMANDS = ".agent-os/commands"
ACTIONS = ["modernize-deps", "organize-structure", "propagate-commands"]


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "source" / COMMANDS
    source.mkdir(parents=True)
    (source / "alpha.py").write_text("# new")
    for name in ("good", "other"):
        (tmp_path / name / ".git").mkdir(parents=True)
        (tmp_path / name / "pyproject.toml").touch()

    def invoke(action, *args):
        source_args = ["--source", "source"] if action == "propagate-commands" else []
        monkeypatch.setattr(sys, "argv", ["devtools", action, *source_args, *args])
        return cli.main()

    return invoke


def test_only_selected_command_is_installed(tmp_path, run):
    (tmp_path / "source" / COMMANDS / "beta.py").write_text("# new")
    target = tmp_path / "good"
    (target / COMMANDS).mkdir(parents=True)
    beta = target / COMMANDS / "beta.py"
    beta.write_text("# local")
    assert run("propagate-commands", "--repos", "good", "--commands", "/alpha", "--force") == 0
    assert beta.read_text() == "# local"
    assert (target / COMMANDS / "alpha.py").read_text() == "# new"
    registry = json.loads((target / ".command-registry.json").read_text())
    assert list(registry["commands"]) == ["/alpha"]


def test_unknown_selection_aborts_before_writes(tmp_path, run):
    assert run("propagate-commands", "--repos", "good", "--commands", "/alpha", "/typo") != 0
    assert not (tmp_path / "good" / COMMANDS).exists()


def test_command_replacement_requires_force(tmp_path, run):
    commands = tmp_path / "good" / COMMANDS
    commands.mkdir(parents=True)
    local = commands / "alpha.py"
    local.write_text("# local")
    assert run("propagate-commands", "--repos", "good") == 1
    assert local.read_text() == "# local"
    assert run("propagate-commands", "--repos", "good", "--force") == 0
    assert local.read_text() == "# new"


def test_documentation_replacement_requires_force(tmp_path, run):
    doc = tmp_path / "good" / "COMMANDS.md"
    doc.write_text("local")
    assert run("propagate-commands", "--repos", "good") == 0
    assert doc.read_text() == "local"
    assert run("propagate-commands", "--repos", "good", "--force") == 0
    assert "/alpha" in doc.read_text()


def test_copy_failure_preserves_registry_and_fails(tmp_path, run, monkeypatch):
    def denied(*args):
        raise PermissionError("read only")

    registry = tmp_path / "good" / ".command-registry.json"
    registry.write_text('{"commands": {"/local": {}}}')
    monkeypatch.setattr(propagate_commands.shutil, "copy2", denied)
    assert run("propagate-commands", "--repos", "good", "--force") == 1
    assert "/local" in json.loads(registry.read_text())["commands"]


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("option,path", [
    ("--target-dir", ""), ("--target-dir", "absent"),
    ("--target-dir", "file"), ("--repos", ""), ("--repos", "file"),
])
def test_invalid_paths_are_rejected(tmp_path, run, action, option, path):
    (tmp_path / "file").touch()
    assert run(action, option, path, "--dry-run") != 0


@pytest.mark.parametrize("option", ["--target-dir", "--repos"])
def test_empty_path_cannot_write_to_current_directory(tmp_path, run, option):
    assert run("propagate-commands", option, "", "--force") != 0
    assert not (tmp_path / COMMANDS).exists()
    assert not (tmp_path / "good" / COMMANDS).exists()


@pytest.mark.parametrize("action", ACTIONS)
def test_missing_repository_rejects_entire_request(tmp_path, run, action):
    assert run(action, "--repos", "good", "missing", "--dry-run") != 0
    assert run(action, "--repos", "good", "missing") != 0
    assert not (tmp_path / "good" / COMMANDS).exists()


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("workers", ["0", "-1"])
def test_parallel_must_be_positive(run, action, workers):
    with pytest.raises(SystemExit) as error:
        run(action, "--repos", "good", "other", "--parallel", workers)
    assert error.value.code == 2


def test_selected_force_preserves_unrelated_registry_entries(tmp_path, run):
    registry = tmp_path / "good" / ".command-registry.json"
    registry.write_text('{"commands": {"/beta": {"description": "local"}}}')
    assert run("propagate-commands", "--repos", "good", "--commands", "/alpha", "--force") == 0
    commands = json.loads(registry.read_text())["commands"]
    assert commands["/beta"] == {"description": "local"}
    assert "/alpha" in commands


def test_unreadable_registry_is_not_replaced_without_force(tmp_path, run):
    registry = tmp_path / "good" / ".command-registry.json"
    registry.write_text("incomplete")
    assert run("propagate-commands", "--repos", "good") == 1
    assert registry.read_text() == "incomplete"


def test_empty_source_cannot_select_local_commands(tmp_path, run):
    (tmp_path / COMMANDS).mkdir(parents=True)
    (tmp_path / COMMANDS / "local.py").write_text("# local")
    assert run("propagate-commands", "--source", "", "--repos", "good") != 0
    assert not (tmp_path / "good" / COMMANDS).exists()


def test_command_path_must_not_be_a_directory(tmp_path, run):
    destination = tmp_path / "good" / COMMANDS / "alpha.py"
    destination.mkdir(parents=True)
    assert run("propagate-commands", "--repos", "good", "--force") == 1
    assert not list(destination.iterdir())
