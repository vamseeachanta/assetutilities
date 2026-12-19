# ABOUTME: engine() as a library inside a program with its own command line (#258).
# ABOUTME: Runs in a plain Python process, because pytest itself used to change the result.

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from assetutilities import __main__ as command_line
from assetutilities.common.ApplicationManager import ConfigureApplicationInputs
from assetutilities.common.cli_parser import parse_hybrid_arguments
from assetutilities.engine import engine

SOURCE = Path(__file__).resolve().parents[2] / "src"

# The host program has a YAML file and an option of its own, which are not ours.
HOST_PROGRAM = """
import json, sys
from assetutilities.engine import engine

def names(result):
    files = result["file_management"]["input_files"]["yml"]
    return sorted(str(name).replace("\\\\", "/").rsplit("/", 1)[-1] for name in files)

cfg = json.load(open("cfg.json"))
answer = {"file": names(engine("input.yml")), "cfg": names(engine(cfg=cfg))}
sys.argv[1:] = ["--verbose"]
answer["file, option first"] = names(engine("input.yml"))
answer["cfg, option first"] = names(engine(cfg=cfg))
print("ANSWER " + json.dumps(answer))
"""


def selection(directory, regex):
    """A file_management run that lists the .yml files whose name fits ``regex``."""
    return {
        "basename": "file_management",
        "file_management": {
            "flag": True,
            "input_directory": str(directory),
            "filename": {"extension": ["yml"], "filters": {"regex": regex}},
        },
    }


@pytest.fixture
def folder(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for name in ("from_file.yml", "from_cfg.yml", "from_host.yml"):
        (data / name).write_text("a: 1\n")
    for name, regex in [("input.yml", "file"), ("host.yml", "host")]:
        (tmp_path / name).write_text(yaml.safe_dump(selection(data, regex)))
    (tmp_path / "cfg.json").write_text(json.dumps(selection(data, "cfg")))
    return tmp_path


def run_plain_python(folder, *arguments):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST")}
    environment["PYTHONPATH"] = str(SOURCE)
    return subprocess.run(
        [sys.executable, *arguments],
        cwd=folder,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_host_program_arguments_are_not_read(folder):
    (folder / "host.py").write_text(HOST_PROGRAM)
    result = run_plain_python(folder, "host.py", "host.yml", "--verbose")
    assert result.returncode == 0, result.stderr[-2000:]
    (line,) = [x for x in result.stdout.splitlines() if x.startswith("ANSWER ")]
    assert json.loads(line.removeprefix("ANSWER ")) == {
        "file": ["from_file.yml"],
        "cfg": ["from_cfg.yml"],
        "file, option first": ["from_file.yml"],
        "cfg, option first": ["from_cfg.yml"],
    }


def test_module_command_line_takes_a_file_and_overrides(folder):
    result = run_plain_python(
        folder, "-m", "assetutilities", "input.yml", "--meta", "label=night"
    )
    assert result.returncode == 0, result.stderr[-2000:]
    saved = yaml.unsafe_load((folder / "results" / "input_night.yml").read_text())
    assert [Path(name).name for name in saved["file_management"]["input_files"]["yml"]] == [
        "from_file.yml"
    ]


class TestModuleCommandLine:
    @pytest.mark.parametrize("arguments", [[], ["--help"]])
    def test_usage_without_an_input_file(self, arguments):
        with pytest.raises(SystemExit, match="usage: python -m assetutilities"):
            command_line.main(arguments)

    def test_absent_input_file(self):
        with pytest.raises(FileNotFoundError, match="absent.yml not found"):
            command_line.main(["absent.yml"])


class TestEngineArguments:
    def test_one_input_is_required(self):
        with pytest.raises(ValueError, match="input file or a configuration"):
            engine()

    def test_overrides_change_the_given_configuration(self, folder, monkeypatch):
        monkeypatch.chdir(folder)
        overrides = {"file_management": {"filename": {"filters": {"regex": "host"}}}}
        result = engine(cfg=selection(folder / "data", "cfg"), overrides=overrides)
        (name,) = result["file_management"]["input_files"]["yml"]
        assert Path(name).name == "from_host.yml"

    @pytest.mark.parametrize("options", [{"embed": True}, {"config_flag": False}])
    def test_overrides_are_never_dropped_silently(self, options):
        with pytest.raises(ValueError, match="overrides"):
            engine(cfg={"basename": "x"}, overrides={"a": 1}, **options)

    def test_given_configuration_is_not_changed(self, folder, monkeypatch):
        monkeypatch.chdir(folder)
        cfg = selection(folder / "data", "cfg")
        engine(cfg=cfg)
        assert cfg == selection(folder / "data", "cfg")


class TestArgumentList:
    def test_command_line_is_the_fallback_without_a_file(self, folder, monkeypatch):
        """The command lines of other packages call the parser this way."""
        monkeypatch.setattr(sys, "argv", ["program", str(folder / "host.yml"), "--a", "1"])
        expected = (str(folder / "host.yml"), {"a": 1})
        assert parse_hybrid_arguments() == expected
        assert ConfigureApplicationInputs().validate_arguments_run_methods(None) == expected

    def test_command_line_is_ignored_with_a_file_or_a_list(self, folder, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["program", str(folder / "host.yml"), "--a", "1"])
        file = str(folder / "input.yml")
        assert parse_hybrid_arguments(file) == (file, {})
        assert parse_hybrid_arguments(argv=[]) == (None, {})
        assert parse_hybrid_arguments(argv=[file, "--b", "2"]) == (file, {"b": 2})

    def test_two_files_are_refused(self, folder):
        file = str(folder / "input.yml")
        with pytest.raises(Exception, match="2 Input files"):
            parse_hybrid_arguments(file, argv=[file])
