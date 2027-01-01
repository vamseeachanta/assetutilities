"""Command discovery and preservation of local registry settings."""

import json

import pytest

from assetutilities.devtools.propagate_commands import CommandPropagator


@pytest.fixture
def propagation(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    commands = source / "slash_commands"
    commands.mkdir(parents=True)
    (commands / "check.py").write_text("# /check\nvalue = 1\n")
    target.mkdir()
    propagator = CommandPropagator(source, tmp_path)
    propagator.discover_commands()
    return propagator, target


def test_registry_keeps_unrelated_data(propagation):
    propagator, target = propagation
    registry = target / ".command-registry.json"
    registry.write_text(json.dumps({
        "commands": {"/mine": {}, "/check": {"enabled": False}},
        "settings": {"local": True},
    }))
    assert propagator.propagate_to_repository(target)["success"]
    saved = json.loads(registry.read_text())
    assert saved["settings"] == {"local": True}
    assert saved["commands"]["/check"]["enabled"] is False
    assert set(saved["commands"]) == {"/mine", "/check"}


def test_numbered_commands_install_separately(propagation):
    propagator, target = propagation
    source = propagator.source_repo / "slash_commands"
    (source / "one.py").write_text("# /load1\nvalue = 1\n")
    (source / "two.py").write_text('"""/load2"""\nvalue = 2\n')
    propagator.discover_commands()
    result = propagator.propagate_to_repository(target)
    assert set(result["commands_installed"]) == {"/check", "/load1", "/load2"}
    for i in (1, 2):
        assert f"value = {i}" in (target / f".agent-os/commands/load{i}.py").read_text()


def test_duplicate_declarations_rejected(propagation):
    propagator, _ = propagation
    (propagator.source_repo / "slash_commands/other.py").write_text("# /check\n")
    with pytest.raises(ValueError, match="/check"):
        propagator.discover_commands()
