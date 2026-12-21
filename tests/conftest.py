# ABOUTME: Pytest configuration for AssetUtilities test discovery
# ABOUTME: Handles import paths and platform-specific test skipping

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path
from typing import Iterable

# File-rendering tests and their subprocesses do not need a desktop or Tcl/Tk.
os.environ["MPLBACKEND"] = "Agg"

import pytest
from loguru import logger


def _unique_paths(paths: Iterable[Path]) -> list[Path]:
    seen: set[str] = set()
    ordered: list[Path] = []
    for path in paths:
        resolved = str(path.resolve())
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(Path(resolved))
    return ordered


def _extend_sys_path() -> None:
    project_root = Path(__file__).resolve().parent.parent
    src_dir = project_root / "src"
    assetutilities_modules_dir = src_dir / "assetutilities" / "modules"
    modules_dir = src_dir / "modules"
    tests_dir = Path(__file__).parent

    candidate_paths: list[Path] = [project_root, src_dir, tests_dir]

    # Add both module directories if they exist
    if assetutilities_modules_dir.exists():
        candidate_paths.append(assetutilities_modules_dir)

    if modules_dir.exists():
        candidate_paths.append(modules_dir)
        # Add each leaf directory that contains Python files so bare imports
        # like ``import ai_persistence_system`` keep working.
        for path in modules_dir.rglob("*.py"):
            candidate_paths.append(path.parent)

    for path in reversed(_unique_paths(candidate_paths)):
        sys.path.insert(0, str(path))


_extend_sys_path()


# Exporting a range as a picture needs Microsoft Excel.
WINDOWS_ONLY_SEGMENTS = {"excel_utilities"}

ORCAFLEX_SENTINELS = ("orcaflex", "orca_flex", "orcawave")


def pytest_ignore_collect(path, config):  # type: ignore[override]
    path_obj = Path(str(path))
    parts = {part.lower() for part in path_obj.parts}
    path_lower = path_obj.as_posix().lower()

    if any(sentinel in path_lower for sentinel in ORCAFLEX_SENTINELS):
        return True

    if not platform.system().lower().startswith("win") and parts & WINDOWS_ONLY_SEGMENTS:
        return True

    return False


def pytest_configure(config: pytest.Config) -> None:
    """Run each benchmark once unless timings are asked for.

    Calibrating and timing a benchmark took about 8 s per test in a plain run.
    ``--benchmark-only`` (the nightly benchmark step) or ``--benchmark-enable``
    still time them; a plain run checks their assertions once.
    """
    if config.pluginmanager.hasplugin("benchmark") and not (
        config.getoption("benchmark_only") or config.getoption("benchmark_enable")
    ):
        config.option.benchmark_disable = True


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:  # noqa: D401
    """Skip Windows-specific and OrcaFlex-dependent tests on incompatible hosts."""

    is_windows = platform.system().lower().startswith("win")

    for item in items:
        path = Path(item.fspath.strpath)
        parts = {part.lower() for part in path.parts}

        if not is_windows and parts & WINDOWS_ONLY_SEGMENTS:
            item.add_marker(
                pytest.mark.skip(reason="Test requires Windows-specific Excel/Word stack"),
            )
            continue

        path_lower = path.as_posix().lower()
        if any(sentinel in path_lower for sentinel in ORCAFLEX_SENTINELS):
            item.add_marker(
                pytest.mark.skip(reason="Test depends on OrcaFlex tooling not available in CI"),
            )


@pytest.fixture
def caplog(caplog):
    """Let ``caplog`` also see the loguru messages of the library modules."""

    def wanted(record):
        return record["level"].no >= caplog.handler.level

    # An earlier test may have set up logging, which passes loguru messages on to
    # standard logging. With both ways open, caplog would see each message twice.
    logger.remove()
    logger.add(caplog.handler, format="{message}", level=0, filter=wanted)
    yield caplog
    logger.remove()
    logger.add(sys.stderr)


@pytest.fixture
def config_file():
    """Fixture providing a test configuration file path."""
    tests_dir = Path(__file__).parent
    return str(tests_dir / "test_config.yml")
