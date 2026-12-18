# ABOUTME: Regression and branch tests for ApplicationManager configuration and engine errors.
# ABOUTME: Covers custom input merging, result folders, timing and result serialisation.

import sys
from pathlib import Path

import numpy as np
import pytest
import yaml
from assetutilities.common.ApplicationManager import (
    ConfigureApplicationInputs,
    applicationTimer,
)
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
