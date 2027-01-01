# ABOUTME: Regression and branch tests for ApplicationManager configuration and engine errors.
# ABOUTME: Covers custom input merging, result folders, timing and result serialisation.

import datetime
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml
from assetutilities.common.ApplicationManager import (
    ConfigureApplicationInputs,
    applicationTimer,
)
from assetutilities.common import ApplicationManager
from assetutilities.common.cli_parser import merge_cli_with_config, parse_cli_arguments
from assetutilities.engine import engine


@pytest.fixture
def manager():
    return ConfigureApplicationInputs()


class TestStandardizeYmlData:
    def test_everything_survives_a_safe_yaml_round_trip(self, manager):
        data = {
            "flag": np.bool_(True),
            "half": np.float16(1.5),
            "count": np.int8(3),
            "text": np.str_("x"),
            "array": np.array([[1, 2]]),
            "pair": (np.float64(1.0), Path("a")),
            "nested": [{"v": np.int64(1)}],
            "plain": None,
        }
        result = manager.standardize_yml_data(data)
        assert yaml.safe_load(yaml.safe_dump(result)) == {
            "flag": True,
            "half": 1.5,
            "count": 3,
            "text": "x",
            "array": [[1, 2]],
            "pair": [1.0, "a"],
            "nested": [{"v": 1}],
            "plain": None,
        }


class TestCustomInputs:
    RUN = {
        "CustomInputs": "a: {y: 3}\\nb: 4",
        "DefaultInputFile": None,
        "RunName": "run",
    }

    def test_text_inputs_update_the_defaults(self, manager, tmp_path):
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {"a": {"x": 1, "y": 2}}
        manager.get_custom_file(self.RUN, inputfile="ignored.yml")
        assert manager.customYaml is None
        assert manager.generateYMLInput(self.RUN, {"c": 5}) == {
            "a": {"x": 1, "y": 3},
            "b": 4,
            "c": 5,
        }
        # The packaged defaults must not collect values from one run.
        assert manager.ApplicationInputFile_dict == {"a": {"x": 1, "y": 2}}

    def test_text_inputs_can_name_a_default_file(self, manager, tmp_path):
        default = tmp_path / "default.yml"
        default.write_text("d: 1\n")
        run = {**self.RUN, "DefaultInputFile": str(default)}
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(run)
        assert manager.generateYMLInput(run, {}) == {"a": {"y": 3}, "b": 4, "d": 1}

    def test_run_name_and_label_make_the_file_name(self, manager, tmp_path):
        manager.get_custom_file(self.RUN)
        cfg = manager.get_application_configuration_parameters(
            self.RUN, "base", {"meta": {"label": "L"}}, root_folder=str(tmp_path)
        )
        assert cfg["Analysis"]["file_name_for_overwrite"] == "run_L"
        assert cfg["Analysis"]["file_name"].startswith("run_L_")
        assert (tmp_path / "logs").is_dir()

    def test_unreadable_custom_file_raises_with_its_name(self, manager, tmp_path):
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.customYaml = str(tmp_path / "absent.yml")
        manager.CustomInputs = None
        with pytest.raises(ValueError, match="absent.yml"):
            manager.generateYMLInput(None, {})

    def test_unknown_basename_raises(self, manager):
        with pytest.raises(FileNotFoundError, match="no_such_basename"):
            manager.unify_application_and_default_and_custom_yamls(
                None, "assetutilities", "no_such_basename", {}
            )


class TestResultFolder:
    def test_absolute_output_directory_and_tracking(self, manager, tmp_path):
        target = tmp_path / "out"
        cfg = {
            "Analysis": {"analysis_root_folder": str(tmp_path)},
            "file_management": {"output_directory": str(target)},
            "_config_dir_path": "dir",
            "_config_file_path": "file",
        }
        folders, updated = manager.configure_result_folder(None, cfg)
        assert folders["result_folder"] == str(target)
        assert (target / "Data").is_dir() and (target / "Plot").is_dir()
        assert updated["Analysis"]["_config_dir_path"] == "dir"
        assert updated["Analysis"]["_config_file_path"] == "file"

    def test_embed_requires_a_root(self, manager):
        with pytest.raises(ValueError, match="requires both"):
            manager.configure_embed({}, "base", None)


def test_timer_returns_the_result_and_keeps_the_name():
    @applicationTimer
    def add(a, b=1):
        return a + b

    assert add(1, b=2) == 3
    assert add.__name__ == "add"


class TestEngineErrors:
    def test_empty_input_file_is_reported(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["pytest"])
        path = tmp_path / "empty.yml"
        path.write_text("")
        with pytest.raises(ValueError, match="no configuration found in .*empty.yml"):
            engine(str(path))

    def test_basename_is_required(self):
        with pytest.raises(ValueError, match="basename not found"):
            engine(cfg={"a": 1}, config_flag=False)

    def test_unknown_basename_is_rejected(self):
        with pytest.raises(Exception, match="no_such_basename not found"):
            engine(cfg={"basename": "no_such_basename"}, config_flag=False)


def test_custom_yaml_overrides_nested_defaults(manager, tmp_path):
    (tmp_path / "A.csv").write_text("force\n150\n20\n")
    (tmp_path / "B.csv").write_text("force\n50\n20\n")
    defaults = tmp_path / "defaults.yml"
    defaults.write_text("loads: {file: B.csv, speed: 5, units: kN}\n")
    custom = tmp_path / "custom.yml"
    custom.write_text(f"default_yaml: {defaults.as_posix()}\nloads: {{file: A.csv}}\n")
    manager.ApplicationInputFile = str(tmp_path / "base.yml")
    manager.ApplicationInputFile_dict = {"loads": {"units": "N", "case": 1}}
    manager.get_custom_file(inputfile=str(custom))
    cfg = manager.generateYMLInput(None, {"loads": {"speed": 10}})
    assert pd.read_csv(tmp_path / cfg["loads"]["file"])["force"].max() == 150
    assert cfg["loads"] == {"file": "A.csv", "case": 1, "speed": 10, "units": "kN"}


@pytest.mark.parametrize("field", ["run_dict", "cfg_argv_dict"])
@pytest.mark.parametrize("bad", [
    False, np.bool_(True), np.ma.masked, np.nan, np.int32(1), np.timedelta64(1, "s"),
    datetime.timedelta(days=1), datetime.datetime(2026, 1, 1), 1j, "invalid",
])
def test_merge_requires_mappings(manager, field, bad):
    manager.ApplicationInputFile = "not-a-file"
    manager.ApplicationInputFile_dict = {}
    manager.get_custom_file({})
    inputs = {"run_dict": {}, "cfg_argv_dict": {}}
    inputs[field] = bad
    with pytest.raises(ValueError, match=field):
        manager.generateYMLInput(**inputs)


def test_merge_requires_override_mapping_even_without_run_values(manager):
    manager.ApplicationInputFile = "not-a-file"
    manager.ApplicationInputFile_dict = {}
    manager.get_custom_file(None)
    with pytest.raises(ValueError, match="cfg_argv_dict"):
        manager.generateYMLInput(None, None)


def test_repeated_options_preserve_sibling_overrides():
    args = parse_cli_arguments(
        ["--loads", "case.force=150", "--loads", "case.speed=10"]
    )
    cfg = merge_cli_with_config({"loads": {"case": {"force": 100}}}, args)
    assert cfg["loads"]["case"] == {"force": 150, "speed": 10}


def test_equals_option_overrides_load():
    args = parse_cli_arguments(["--load=150"])
    assert merge_cli_with_config({"load": 100}, args) == {"load": 150}


def test_dotted_inputs_keep_distinct_outputs(manager, tmp_path):
    for index, force in enumerate([50, 100], start=1):
        manager.get_custom_file(inputfile=str(tmp_path / f"storm.{index}.yml"))
        cfg = {"force": force, "default": {"config": {"overwrite": {"output": True}}}}
        manager.get_application_configuration_parameters(None, "base", cfg)
        manager.save_cfg(manager.configure_overwrite_filenames(cfg))
    results = tmp_path / "results"
    assert {
        p.name: yaml.safe_load(p.read_text())["force"] for p in results.glob("*.yml")
    } == {
        "storm.1.yml": 50,
        "storm.2.yml": 100,
    }


@pytest.mark.parametrize("embed", [False, True])
def test_overwrite_disabled_keeps_simultaneous_runs(
    manager, tmp_path, monkeypatch, embed
):
    instant = datetime.datetime(2026, 1, 2, 3, 4)

    class Clock(datetime.datetime):
        @classmethod
        def now(cls):
            return instant

    monkeypatch.setattr(ApplicationManager, "datetime", SimpleNamespace(datetime=Clock))
    manager.get_custom_file(inputfile=str(tmp_path / "sweep.yml"))
    for force in (50, 100):
        cfg = {"force": force, "default": {"config": {"overwrite": {"output": False}}}}
        if embed:
            cfg = manager.configure_embed(cfg, "sweep", str(tmp_path))
        else:
            manager.get_application_configuration_parameters(None, "sweep", cfg)
            manager.configure_overwrite_filenames(cfg)
        manager.save_cfg(cfg)
    files = (tmp_path / "results").glob("sweep_*.yml")
    assert sorted(yaml.safe_load(p.read_text())["force"] for p in files) == [50, 100]


def test_cli_label_keeps_leading_zeros(manager, tmp_path):
    cfg = parse_cli_arguments(["--meta", "label=001"])
    manager.get_custom_file(inputfile=str(tmp_path / "run.yml"))
    manager.get_application_configuration_parameters(None, "base", cfg)
    assert cfg["Analysis"]["file_name_for_overwrite"] == "run_001"


def test_embed_accepts_numeric_label(manager, tmp_path):
    cfg = manager.configure_embed({"meta": {"label": 42}}, "run", str(tmp_path))
    assert cfg["Analysis"]["file_name_for_overwrite"] == "run_42"


class TestEmptyCustomInputs:
    """An empty YAML document is an empty mapping (#426 after-merge read, point 1)."""

    @pytest.mark.parametrize("text", ["", "   ", "# only a comment", "\\n# c\\n"])
    def test_empty_text_keeps_defaults_and_overrides(self, manager, tmp_path, text):
        default = tmp_path / "default.yml"
        default.write_text("loads: {force: 150, speed: 5}\n")
        run = {"CustomInputs": text, "DefaultInputFile": str(default), "RunName": "r"}
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(run)
        cfg = manager.generateYMLInput(run, {"loads": {"speed": 10}})
        assert cfg == {"loads": {"force": 150, "speed": 10}}

    def test_empty_custom_file_keeps_defaults_and_overrides(self, manager, tmp_path):
        custom = tmp_path / "custom.yml"
        custom.write_text("# nothing to change\n")
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {"loads": {"force": 150, "speed": 5}}
        manager.get_custom_file(None, inputfile=str(custom))
        cfg = manager.generateYMLInput(None, {"loads": {"speed": 10}})
        assert cfg == {"loads": {"force": 150, "speed": 10}}

    @pytest.mark.parametrize("text", ["[]", "false", "0", "null", "~", '""'])
    @pytest.mark.parametrize("from_file", [False, True])
    def test_explicit_non_mapping_cannot_select_defaults(
        self, manager, tmp_path, text, from_file
    ):
        default = tmp_path / "defaults.yml"
        default.write_text("loads: {force: 150, speed: 5}\n")
        manager.ApplicationInputFile = str(default)
        if from_file:
            custom = tmp_path / "custom.yml"
            custom.write_text(text)
            run = None
            manager.get_custom_file(run, inputfile=str(custom))
        else:
            run = {"CustomInputs": text, "DefaultInputFile": str(default)}
            manager.get_custom_file(run)
        with pytest.raises(ValueError, match="custom.yml" if from_file else "CustomInputs"):
            manager.generateYMLInput(run, {"loads": {"speed": 10}})

    @pytest.mark.parametrize("text", ["- 150\\n- 5", "150", "[force, speed]", "a: [1"])
    def test_text_that_is_not_a_mapping_is_refused(self, manager, text):
        run = {"CustomInputs": text, "DefaultInputFile": None, "RunName": "r"}
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(run)
        with pytest.raises(ValueError, match="CustomInputs"):
            manager.generateYMLInput(run, {})

    @pytest.mark.parametrize(
        "value",
        [True, np.bool_(True), np.int64(1), np.nan, 1.5 + 0j, np.timedelta64(1, "D"),
         datetime.datetime(2026, 1, 1), np.ma.masked, b"a: 1"],
    )
    def test_custom_inputs_that_are_not_text_are_refused(self, manager, value):
        run = {"CustomInputs": value, "DefaultInputFile": None, "RunName": "r"}
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(run)
        with pytest.raises(ValueError, match="CustomInputs"):
            manager.generateYMLInput(run, {})

    def test_default_file_that_is_not_a_mapping_is_refused(self, manager, tmp_path):
        default = tmp_path / "default.yml"
        default.write_text("- 150\n- 5\n")
        run = {"CustomInputs": "a: 1", "DefaultInputFile": str(default), "RunName": "r"}
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(run)
        with pytest.raises(ValueError, match="default.yml"):
            manager.generateYMLInput(run, {})


class TestInputFilePathsMustBePaths:
    """A file argument that is not a path must not reach open() as a descriptor.

    open(True) or open(np.int64(1)) opens descriptor 1, and the ``with`` block
    then closes the host's standard output; 0 would read standard input.
    """

    BAD = [True, np.bool_(False), np.int64(1), 0, np.nan, 1.5 + 0j,
           np.timedelta64(1, "D"), datetime.datetime(2026, 1, 1), np.ma.masked, b"d.yml"]

    @staticmethod
    def _stdout_still_open():
        import os

        os.fstat(1)  # raises OSError when descriptor 1 was closed

    @pytest.mark.parametrize("value", BAD)
    def test_default_input_file_must_be_a_path(self, manager, value):
        run = {"CustomInputs": "a: 1", "DefaultInputFile": value, "RunName": "r"}
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(run)
        with pytest.raises(ValueError, match="DefaultInputFile"):
            manager.generateYMLInput(run, {})
        self._stdout_still_open()

    @pytest.mark.parametrize("value", ["1", "true", "0"])
    def test_default_yaml_in_a_custom_file_must_be_a_path(self, manager, tmp_path, value):
        custom = tmp_path / "custom.yml"
        custom.write_text(f"default_yaml: {value}\n")
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(None, inputfile=str(custom))
        with pytest.raises(ValueError, match="default_yaml"):
            manager.generateYMLInput(None, {})
        self._stdout_still_open()

    @pytest.mark.parametrize("value", [True, np.int64(1), np.nan, np.timedelta64(1, "D")])
    def test_custom_input_file_must_be_a_path(self, manager, value):
        manager.ApplicationInputFile = "not-a-file"
        manager.ApplicationInputFile_dict = {}
        manager.get_custom_file(None, inputfile=value)
        with pytest.raises(ValueError, match="input file"):
            manager.generateYMLInput(None, {})
        self._stdout_still_open()

    def test_path_objects_and_text_paths_still_work(self, manager, tmp_path):
        default = tmp_path / "default.yml"
        default.write_text("loads: {force: 150, speed: 5}\n")
        for path in (default, str(default)):
            run = {"CustomInputs": "", "DefaultInputFile": path, "RunName": "r"}
            manager.ApplicationInputFile = "not-a-file"
            manager.ApplicationInputFile_dict = {}
            manager.get_custom_file(run)
            cfg = manager.generateYMLInput(run, {"loads": {"speed": 10}})
            assert cfg == {"loads": {"force": 150, "speed": 10}}
