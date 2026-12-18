# ABOUTME: Tests that runs sharing one folder can start together, and that no module is shadowed.
# ABOUTME: The folders are reported as missing first, as a second process sees them in a race.

import logging
import os
from datetime import datetime
from pathlib import Path

import assetutilities
import pytest
from assetutilities.agent_os.commands.context.embedding import ContextCache
from assetutilities.common.ApplicationManager import ConfigureApplicationInputs
from assetutilities.common.set_logging import set_logging
from loguru import logger


@pytest.fixture
def folder_appears_after_the_check(monkeypatch):
    """Make ``os.path.exists`` miss ``logs``, as when another run is creating it."""
    real_exists = os.path.exists
    monkeypatch.setattr(
        os.path,
        "exists",
        lambda path: False if Path(path).name == "logs" else real_exists(path),
    )


@pytest.fixture
def restore_logging():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    logger.remove()
    for handler in root.handlers[:]:
        root.removeHandler(handler)
        if handler not in handlers:
            handler.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)


def test_application_configuration_accepts_a_log_folder_made_by_another_run(
    tmp_path, folder_appears_after_the_check
):
    (tmp_path / "logs").mkdir()
    manager = ConfigureApplicationInputs()
    manager.customYaml = str(tmp_path / "input.yml")
    manager.CustomInputs = None
    cfg = manager.get_application_configuration_parameters({}, "probe", {})
    assert cfg["Analysis"]["log_folder"] == os.path.join(str(tmp_path), "logs")


def test_logging_setup_accepts_a_log_folder_made_by_another_run(
    tmp_path, folder_appears_after_the_check, restore_logging
):
    (tmp_path / "logs").mkdir()
    cfg = {
        "default": {"log_level": "INFO"},
        "Analysis": {"log_folder": str(tmp_path / "logs"), "file_name": "run"},
    }
    set_logging(cfg)
    assert (tmp_path / "logs" / "run.log").is_file()


@pytest.mark.parametrize("clock_offset_seconds", [-1, 0, 1])
def test_a_zero_maximum_age_never_accepts_the_cache(tmp_path, clock_offset_seconds):
    # The file time can be ahead of datetime.now(), because their clocks tick apart.
    cache = ContextCache(tmp_path)
    cache.save_cache_data({"version": "1.0.0"})
    stamp = datetime.now().timestamp() + clock_offset_seconds
    os.utime(cache.cache_file, (stamp, stamp))
    assert cache.is_valid(max_age_hours=24)
    assert not cache.is_valid(max_age_hours=0)


def test_no_module_is_hidden_by_a_package_of_the_same_name():
    # ``import x.y`` loads x/y/__init__.py and ignores x/y.py, so that code is dead.
    root = Path(assetutilities.__file__).parent
    hidden = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if (path.with_suffix("") / "__init__.py").is_file()
    ]
    assert hidden == []
