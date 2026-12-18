# ABOUTME: Tests that library modules log through loguru, so one set-up reaches all messages.
# ABOUTME: Command line tools and the bridge to standard logging are listed as exceptions.

import ast
import contextlib
from pathlib import Path

import assetutilities
import pytest
from assetutilities.common import utilities
from assetutilities.common.set_logging import PropagateHandler
from loguru import logger

PACKAGE = Path(assetutilities.__file__).parent

# These need the standard module, each for the reason given.
STANDARD_LOGGING = {
    "common/logging_setup.py": "passes loguru messages on to standard logging",
    "common/set_logging.py": "passes loguru messages on to standard logging",
    "common/visualization_components.py": "sets the levels of Matplotlib and Pillow",
    "common/webscraping/scrapper_scrapy.py": "Scrapy logs through the standard module",
    "agent_os/agent_config.py": "command line tool",
    "agent_os/commands/cli_components/error_handler.py": "command line tool",
    "agent_os/commands/cli_components/interface.py": "command line tool",
    "agent_os/commands/cli_components/manager.py": "command line tool",
    "devtools/cli.py": "command line tool",
    "devtools/modernize_deps.py": "command line tool",
    "devtools/organize_structure.py": "command line tool",
    "devtools/propagate_commands.py": "command line tool",
}


def _imports_logging(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import) and any(a.name == "logging" for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "logging":
            return True
    return False


def test_only_the_listed_modules_use_standard_logging():
    found = {
        path.relative_to(PACKAGE).as_posix()
        for path in PACKAGE.rglob("*.py")
        if _imports_logging(path)
    }
    assert found == set(STANDARD_LOGGING)


def test_loguru_calls_have_no_percent_placeholders():
    # loguru fills {} and leaves %s as it is, so the values would be lost.
    wrong = []
    for path in PACKAGE.rglob("*.py"):
        name = path.relative_to(PACKAGE).as_posix()
        if name in STANDARD_LOGGING:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
                and len(node.args) > 1
                and isinstance(node.args[0], ast.Constant)
                and "%" in str(node.args[0].value)
            ):
                wrong.append(f"{name}:{node.lineno}")
    assert wrong == []


def test_one_sink_receives_the_messages_of_a_library_module(tmp_path):
    messages = []
    sink = logger.add(messages.append, format="{name}|{level}|{message}")
    try:
        utilities.is_file_valid_func("absent.txt", str(tmp_path))
    finally:
        logger.remove(sink)
    (message,) = messages
    assert message.startswith("assetutilities.common.utilities|ERROR|File not found")


@pytest.fixture
def logging_set_up_by_an_earlier_test():
    """The state that ``set_logging`` leaves: loguru passes messages on."""
    sink = logger.add(PropagateHandler())
    yield
    with contextlib.suppress(ValueError):
        logger.remove(sink)


def test_caplog_sees_each_library_message_once(
    tmp_path, logging_set_up_by_an_earlier_test, caplog
):
    utilities.is_file_valid_func("absent.txt", str(tmp_path))
    assert caplog.text.count("File not found: absent.txt") == 1
