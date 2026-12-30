"""Exercise the devtools entry point on disposable repositories."""

import json
import os
import subprocess
import sys
from pathlib import Path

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


def test_propagate_utf8_commands_without_utf8_mode(tmp_path):
    source = tmp_path / "source"
    commands = source / ".git-commands"
    commands.mkdir(parents=True)
    (commands / "example.py").write_text(
        '"""/sync\n📍 Synchroniser le dépôt."""', encoding="utf-8"
    )
    target = tmp_path / "target"
    (target / ".git").mkdir(parents=True)

    # Use the ASCII C locale on Linux, keeping console output independent of file I/O.
    env = dict(
        os.environ,
        LC_ALL="C",
        PYTHONCOERCECLOCALE="0",
        PYTHONIOENCODING="utf-8",
        PYTHONPATH=str(Path(cli.__file__).resolve().parents[2]),
    )

    def invoke(*args):
        result = subprocess.run(
            [sys.executable, "-X", "utf8=0", *args],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            encoding="utf-8",
        )
        assert result.returncode == 0, result.stderr
        return result.stdout

    propagate = (
        "-m",
        "assetutilities.devtools.cli",
        "propagate-commands",
        "--source",
        "source",
        "--repos",
        "target",
        "--commands",
        "/sync",
    )
    invoke(*propagate, "--dry-run")

    registry = '{"commands": {"/local": {"description": "📍 déjà là"}}}'
    for repo in (source, target):
        (repo / ".command-registry.json").write_text(registry, encoding="utf-8")
    invoke(*propagate)
    installed = target / ".command-registry.json"
    entries = json.loads(installed.read_text(encoding="utf-8"))["commands"]
    assert entries["/local"]["description"] == "📍 déjà là"
    assert entries["/sync"]["description"] == "📍 Synchroniser le dépôt."
    assert "📍 Synchroniser le dépôt." in (target / "COMMANDS.md").read_text(
        encoding="utf-8"
    )

    # The registry writer escapes Unicode, so also list a hand-written UTF-8 registry.
    installed.write_text(registry, encoding="utf-8")
    assert "📍 déjà là" in invoke("target/slash_commands.py", "--list")


@pytest.mark.parametrize("writer", ["create_command_registry", "create_commands_documentation"])
def test_command_outputs_reject_malformed_names_before_writing(tmp_path, writer):
    propagator = propagate_commands.CommandPropagator(tmp_path, tmp_path)
    write = getattr(propagator, writer)
    for names in ("/sync", [None], [True], [" "], ["/bad\0name"]):
        with pytest.raises(ValueError, match="command"):
            write(tmp_path, names)
    assert not list(tmp_path.iterdir())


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


@pytest.mark.parametrize("options", [(), ("--force",)], ids=["normal", "force"])
@pytest.mark.parametrize("contents", [
    "incomplete", "", "[]", '{"commands": []}', "null", '{"commands": null}',
])
def test_invalid_registry_leaves_no_commands_and_allows_retry(tmp_path, run, options, contents):
    registry = tmp_path / "good" / ".command-registry.json"
    commands = tmp_path / "good" / COMMANDS
    commands.mkdir(parents=True)
    registry.write_text(contents)
    assert run("propagate-commands", "--repos", "good", *options) == 1
    assert registry.read_text() == contents
    assert _installed(commands) == []

    registry.write_text('{"commands": {}}')
    assert run("propagate-commands", "--repos", "good") == 0
    assert _installed(commands) == ["alpha.py"]
    assert "/alpha" in json.loads(registry.read_text())["commands"]


def test_force_checks_registry_before_replacing_a_command(tmp_path, run):
    target = tmp_path / "good"
    commands = target / COMMANDS
    commands.mkdir(parents=True)
    (commands / "alpha.py").write_text("# local")
    (target / ".command-registry.json").write_text('{"commands": false}')
    assert run("propagate-commands", "--repos", "good", "--force") == 1
    assert (commands / "alpha.py").read_text() == "# local"


@pytest.mark.parametrize("step", ["registry", "documentation", "publish"])
def test_late_failure_rolls_back_only_new_commands(tmp_path, run, monkeypatch, step):
    target = tmp_path / "good"
    commands = target / COMMANDS
    commands.mkdir(parents=True)
    (commands / "local.py").write_text("# local")
    registry = target / ".command-registry.json"
    original = '{"commands": {"/local": {}}}'
    registry.write_text(original)

    def denied(*args, **kwargs):
        raise PermissionError("read only")

    with monkeypatch.context() as patch:
        if step == "registry":
            patch.setattr(json, "dump", denied)
        elif step == "publish":
            patch.setattr(Path, "replace", denied)
        else:
            patch.setattr(
                propagate_commands.CommandPropagator, "create_commands_documentation", denied
            )
        assert run("propagate-commands", "--repos", "good", "--force") == 1
    assert _installed(commands) == ["local.py"]
    assert registry.read_text() == original
    assert run("propagate-commands", "--repos", "good") == 0
    assert _installed(commands) == ["alpha.py", "local.py"]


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


@pytest.mark.parametrize("option", ["--target-dir", "--repos"])
@pytest.mark.parametrize("blank", [" ", "\t", "  "])
def test_blank_path_cannot_replace_local_commands(tmp_path, run, option, blank):
    local = []
    for name in ("good", "other"):
        commands = tmp_path / name / COMMANDS
        commands.mkdir(parents=True)
        (commands / "alpha.py").write_text("# local")
        local.append(commands / "alpha.py")
    assert run("propagate-commands", option, blank, "--force") != 0
    assert [path.read_text() for path in local] == ["# local", "# local"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot create a blank name")
@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("blank", [" ", "\t"])
def test_blank_name_is_refused_even_when_it_exists(tmp_path, run, action, blank):
    # On Linux a blank name can be a real directory; Windows maps it to the
    # current directory. Either way the request is refused before any write.
    repo = tmp_path / blank / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "pyproject.toml").touch()
    (tmp_path / blank / ".git").mkdir()
    (tmp_path / blank / "pyproject.toml").touch()
    assert run(action, "--target-dir", blank, "--force" if action == "propagate-commands" else "--dry-run") != 0
    assert run(action, "--repos", blank, "--force" if action == "propagate-commands" else "--dry-run") != 0
    assert not (repo / COMMANDS).exists()
    assert not (tmp_path / blank / COMMANDS).exists()


def test_blank_source_is_refused(tmp_path, monkeypatch, run):
    # The run fixture builds the repositories; the source here is blank.
    monkeypatch.setattr(sys, "argv", ["devtools", "propagate-commands", "--source", " ", "--repos", "good"])
    assert cli.main() != 0
    assert not (tmp_path / "good" / COMMANDS).exists()


def _installed(commands):
    return sorted(p.name for p in commands.iterdir() if p.name != "__init__.py")


def test_refused_command_installs_nothing_and_retry_succeeds(tmp_path, run):
    (tmp_path / "source" / COMMANDS / "beta.py").write_text("# new")
    commands = tmp_path / "good" / COMMANDS
    commands.mkdir(parents=True)
    (commands / "beta.py").write_text("# local")
    assert run("propagate-commands", "--repos", "good") == 1
    assert _installed(commands) == ["beta.py"]
    (commands / "beta.py").unlink()
    assert run("propagate-commands", "--repos", "good") == 0
    assert _installed(commands) == ["alpha.py", "beta.py"]


def test_failed_copy_removes_files_created_by_the_run(tmp_path, run, monkeypatch):
    (tmp_path / "source" / COMMANDS / "beta.py").write_text("# new")
    copy = propagate_commands.shutil.copy2

    def second_fails(source, target):
        if target.name == "beta.py":
            target.write_text("# partial")
            raise PermissionError("read only")
        return copy(source, target)

    monkeypatch.setattr(propagate_commands.shutil, "copy2", second_fails)
    assert run("propagate-commands", "--repos", "good") == 1
    assert _installed(tmp_path / "good" / COMMANDS) == []
    monkeypatch.setattr(propagate_commands.shutil, "copy2", copy)
    assert run("propagate-commands", "--repos", "good") == 0
