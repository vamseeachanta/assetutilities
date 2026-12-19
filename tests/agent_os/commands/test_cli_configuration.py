# ABOUTME: Tests that the command line reads the file given with --config.
# ABOUTME: The yaml import was missing, so every such file was refused with a warning.

import pytest
from assetutilities.agent_os.commands.cli_components.interface import (
    CommandLineInterface,
)
from assetutilities.agent_os.commands.cli_components.models import ParsedCommand


def _load(path, **given):
    parsed = ParsedCommand(command="create-module-agent", module_name="m", **given)
    CommandLineInterface()._load_configuration(str(path), parsed)
    return parsed


def test_settings_are_applied(tmp_path, capsys):
    path = tmp_path / "agent.yml"
    path.write_text("default_repos: [one, two]\ncontext_cache: false\n")
    parsed = _load(path)
    assert (parsed.repos, parsed.context_cache) == (["one", "two"], False)
    assert capsys.readouterr().err == ""


def test_repositories_given_on_the_command_line_win(tmp_path):
    path = tmp_path / "agent.yml"
    path.write_text("default_repos: [one]\n")
    assert _load(path, repos=["mine"]).repos == ["mine"]


def test_an_empty_file_changes_nothing(tmp_path, capsys):
    (tmp_path / "agent.yml").write_text("")
    assert _load(tmp_path / "agent.yml").repos == []
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("text", [None, "a: [1"])
def test_a_bad_file_is_reported_on_the_error_stream(tmp_path, capsys, text):
    path = tmp_path / "agent.yml"
    if text is not None:
        path.write_text(text)
    _load(path)
    output = capsys.readouterr()
    assert "Failed to load configuration" in output.err
    assert output.out == ""
