"""Exercise the standalone scripts as callers in another working directory."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


CLI = Path(__file__).resolve().parents[2] / "src" / "assetutilities" / "cli"
BASIC = "create-spec.py"
ENHANCED = "create-spec-enhanced.py"
RUNNER = "run_slash_command.py"


def run_script(cwd, script, *args, encoding="utf-8"):
    return subprocess.run(
        [sys.executable, CLI / script, *args],
        cwd=cwd,
        env={**os.environ, "PYTHONIOENCODING": encoding},
        capture_output=True,
        encoding=encoding,
        timeout=10,
    )


@pytest.mark.parametrize(
    "script,args,count",
    [
        (BASIC, ["beam"], 4),
        (ENHANCED, ["beam", "loads", "research"], 6),
    ],
)
def test_repeat_preserves_all_edits(tmp_path, script, args, count):
    assert run_script(tmp_path, script, *args).returncode == 0
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) == count
    for path in files:
        path.write_text("edited")
    repeat = run_script(tmp_path, script, *args)
    assert [p.read_text() for p in files] == ["edited"] * count
    assert repeat.returncode == 1


def test_default_spec_writes_architecture(tmp_path):
    result = run_script(tmp_path, ENHANCED, "beam")
    assert result.returncode == 0, result.stdout
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) == 7
    diagram = next(tmp_path.rglob("architecture.mmd")).read_text()
    for name in ("InputHandler", "ProcessingEngine", "OutputGenerator"):
        assert "class " + name + " {" in diagram


@pytest.mark.parametrize(
    "name,variant,count",
    [
        ("bug-fix", "minimal", 1),
        ("data-analysis", "research", 6),
    ],
)
def test_variant_without_module(tmp_path, name, variant, count):
    result = run_script(tmp_path, ENHANCED, name, variant)
    assert result.returncode == 0, result.stdout
    specs = tmp_path / ".agent-os" / "specs"
    (root,) = specs.glob(f"*-{name}")
    assert len([p for p in root.rglob("*") if p.is_file()]) == count


@pytest.mark.parametrize(
    "script,args", [(BASIC, []), (ENHANCED, ["loads", "research"])]
)
@pytest.mark.parametrize("name", ["", "  "])
def test_blank_name_creates_nothing(tmp_path, script, args, name):
    result = run_script(tmp_path, script, name, *args)
    assert result.returncode == 1
    assert not list(tmp_path.iterdir())


@pytest.fixture
def caller(tmp_path):
    project = tmp_path / "plant"
    project.mkdir()
    dispatcher = tmp_path / "assetutilities"
    dispatcher.mkdir()
    (dispatcher / "slash_commands.py").write_text(
        "import argparse, pathlib\n"
        "parser = argparse.ArgumentParser()\n"
        "parser.add_argument('command')\n"
        "parser.add_argument('--target-dir')\n"
        "target = pathlib.Path(parser.parse_args().target_dir).resolve()\n"
        "pathlib.Path('target.txt').write_text(str(target))\n"
    )
    return project


@pytest.mark.parametrize("args", [["--target-dir", "."], ["--target-dir=."]])
def test_relative_target_uses_callers_directory(caller, args):
    result = run_script(caller, RUNNER, "/modernize-deps", *args)
    assert result.returncode == 0, result.stderr
    recorded = caller.parent / "assetutilities" / "target.txt"
    assert Path(recorded.read_text()) == caller


@pytest.mark.parametrize(
    "script,args",
    [
        (BASIC, ["frame"]),
        (ENHANCED, ["frame", "loads", "research"]),
        (RUNNER, ["/modernize-deps"]),
    ],
)
def test_windows_console_output(caller, script, args):
    result = run_script(caller, script, *args, encoding="cp1252")
    assert result.returncode == 0, result.stderr
    if script != RUNNER:
        repeat = run_script(caller, script, *args, encoding="cp1252")
        assert repeat.returncode == 1
        assert "UnicodeEncodeError" not in repeat.stderr
