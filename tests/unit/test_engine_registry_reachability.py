"""Every basename the engine advertises dispatches to an importable runner (#279).

The built-in runners import their handler lazily inside ``run()``. A runner
class can therefore register cleanly while the handler it names has moved or
been deleted, and the failure would only show when a user runs that workflow.
These tests read each runner's ``run()`` source, import every
``from <module> import <name>`` it contains and check that the handler method
it calls exists and is callable. The registry is never asked to run a
workflow, so no input files, network or result folders are needed.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import textwrap

import pytest
from assetutilities.engine_registry import EngineRunner, RunnerRegistry, runner_registry


def _run_tree(runner: type[EngineRunner]) -> ast.AST:
    return ast.parse(textwrap.dedent(inspect.getsource(runner.run)))


def _handler_calls(tree: ast.AST) -> list[tuple[str, str]]:
    """Return (imported name, method) pairs for ``Name().method`` and ``Name.method``."""
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        target = node.value
        if isinstance(target, ast.Call):
            target = target.func
        if isinstance(target, ast.Name):
            calls.append((target.id, node.attr))
    return calls


def unreachable_reason(runner: type[EngineRunner]) -> str | None:
    """Return why the runner's handler cannot be reached, or None when it can."""
    tree = _run_tree(runner)
    imported: dict[str, object] = {}
    imports = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    if not imports:
        return "run() imports no handler"
    for node in imports:
        try:
            module = importlib.import_module(node.module or "")
        except Exception as exc:  # report every import failure by name
            return f"cannot import {node.module}: {type(exc).__name__}: {exc}"
        for alias in node.names:
            if not hasattr(module, alias.name):
                return f"{node.module} has no attribute {alias.name}"
            imported[alias.asname or alias.name] = getattr(module, alias.name)
    for name, method in _handler_calls(tree):
        if name not in imported:
            continue
        if not callable(getattr(imported[name], method, None)):
            return f"{name}.{method} is missing or not callable"
    return None


def unreachable_basenames(registry: RunnerRegistry) -> dict[str, str]:
    """Map each registered basename whose handler cannot be reached to the reason."""
    failures = {}
    for basename in registry.names():
        runner = registry.get(basename)
        if runner is None or not callable(runner):
            failures[basename] = "no callable runner registered"
            continue
        reason = unreachable_reason(runner)
        if reason is not None:
            failures[basename] = reason
    return failures


def test_registry_advertises_workflows():
    # Guards against a vacuous pass if the registry were emptied.
    assert len(runner_registry.names()) >= 17


@pytest.mark.parametrize("basename", runner_registry.names())
def test_basename_dispatches_to_importable_runner(basename):
    runner = runner_registry.get(basename)
    assert runner is not None and callable(runner)
    assert isinstance(runner(), EngineRunner)
    assert unreachable_reason(runner) is None, basename


def test_every_basename_is_reachable():
    assert unreachable_basenames(runner_registry) == {}


def test_missing_handler_module_fails_with_its_basename():
    registry = RunnerRegistry()

    @registry.register("ghost_workflow")
    class GhostRunner(EngineRunner):
        def run(self, cfg: dict) -> dict:
            from assetutilities.modules.no_such_module import Ghost

            return Ghost().router(cfg)

    failures = unreachable_basenames(registry)
    assert list(failures) == ["ghost_workflow"]
    assert "assetutilities.modules.no_such_module" in failures["ghost_workflow"]


def test_missing_handler_class_fails_with_its_basename():
    registry = RunnerRegistry()

    @registry.register("renamed_class")
    class RenamedRunner(EngineRunner):
        def run(self, cfg: dict) -> dict:
            from assetutilities.common.file_edit import NoSuchEditor

            return NoSuchEditor().router(cfg)

    assert unreachable_basenames(registry) == {
        "renamed_class": "assetutilities.common.file_edit has no attribute NoSuchEditor"
    }


def test_missing_handler_method_fails_with_its_basename():
    registry = RunnerRegistry()

    @registry.register("renamed_method")
    class RenamedMethodRunner(EngineRunner):
        def run(self, cfg: dict) -> dict:
            from assetutilities.common.file_edit import FileEdit

            return FileEdit().no_such_router(cfg)

    assert unreachable_basenames(registry) == {
        "renamed_method": "FileEdit.no_such_router is missing or not callable"
    }


def test_runner_without_handler_import_is_reported():
    registry = RunnerRegistry()

    @registry.register("stub_workflow")
    class StubRunner(EngineRunner):
        def run(self, cfg: dict) -> dict:
            return cfg

    assert unreachable_basenames(registry) == {
        "stub_workflow": "run() imports no handler"
    }
