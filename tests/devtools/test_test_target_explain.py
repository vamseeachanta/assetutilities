# ABOUTME: Independent fixture expectations for the test-target explanation CLI.
# ABOUTME: Covers selection reasons, ordering, real-selector loading and read-only use.

"""Exercise the diagnostic without depending on the checkout's test homes."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

# This file is in tests/devtools, two directory levels below the repository root.
COMMAND = (
    Path(__file__).resolve().parents[2] / "scripts/diagnostics/explain_test_targets.py"
)


@pytest.fixture
def diagnostic():
    return runpy.run_path(str(COMMAND))


@pytest.fixture
def tree(tmp_path):
    # Independent fixture inventory: tests/{unit,data_store,docs,repo_structure},
    # tests/modules/{alpha,zeta,tests_wip}; source homes alpha,zeta,orphan;
    # docs/ and scripts/ci/. The module homes are deliberately empty directories:
    # select() requires a test home, not a collected test, for source routing.
    for directory in (
        "tests/unit",
        "tests/data_store",
        "tests/docs",
        "tests/repo_structure",
        "tests/modules/alpha",
        "tests/modules/zeta",
        "tests/modules/tests_wip",
        "src/assetutilities/alpha",
        "src/assetutilities/zeta",
        "src/assetutilities/orphan",
        "docs",
        "scripts/ci",
    ):
        (tmp_path / directory).mkdir(parents=True, exist_ok=True)
    # A root-level pytest file belongs in full selection. A decoy selector must
    # never be loaded: --root supplies selection directories, not executable code.
    (tmp_path / "tests/test_root.py").write_text(
        "# fixture\n", encoding="utf-8", newline="\n"
    )
    (tmp_path / "src/assetutilities/orphan/code.py").write_bytes(b"# source\n")
    (tmp_path / "docs/guide.md").write_bytes(b"fixture documentation\n")
    (tmp_path / "scripts/ci/select_test_targets.py").write_text(
        "raise RuntimeError('fixture selector must not execute')\n",
        encoding="utf-8",
        newline="\n",
    )
    return tmp_path


# Expected JSON is hand-enumerated from the fixture inventory above and the
# documented decision tree in scripts/ci/select_test_targets.py, not select().
# Always-on order is unit, data_store; module names sort before contract targets.
ALWAYS = ["tests/unit", "tests/data_store"]
FULL = [
    "tests/data_store",
    "tests/docs",
    "tests/modules",
    "tests/repo_structure",
    "tests/test_root.py",
    "tests/unit",
]


def selection(scope, targets):
    return {"scope": scope, "xdist": targets, "seq": []}


@pytest.mark.parametrize(
    "path,reason,expected",
    [
        (
            "src/assetutilities/orphan/code.py",
            "source-without-test-home",
            selection("skip", ALWAYS),
        ),
        (
            "src/assetutilities/alpha/code.py",
            "source-with-test-home",
            selection("modules", ALWAYS + ["tests/modules/alpha"]),
        ),
        (
            "src/assetutilities/modules/alpha/code.py",
            "source-with-test-home",
            selection("modules", ALWAYS + ["tests/modules/alpha"]),
        ),
        (
            "src/modules/alpha/code.py",
            "source-with-test-home",
            selection("modules", ALWAYS + ["tests/modules/alpha"]),
        ),
        (
            "src/assetutilities/modules/orphan/code.py",
            "source-without-test-home",
            selection("skip", ALWAYS),
        ),
        (
            "src/modules/orphan/code.py",
            "source-without-test-home",
            selection("skip", ALWAYS),
        ),
        ("pyproject.toml", "core", selection("full", FULL)),
        ("src/assetutilities/common/code.py", "core", selection("full", FULL)),
        (
            "config/repo_structure.yml",
            "contract",
            selection("modules", ALWAYS + ["tests/repo_structure"]),
        ),
        (
            "README.md",
            "contract",
            selection("modules", ALWAYS + ["tests/docs"]),
        ),
        (
            "tests/modules/zeta/test_code.py",
            "module-test",
            selection("modules", ALWAYS + ["tests/modules/zeta"]),
        ),
        (
            "tests/modules/tests_wip/test_code.py",
            "module-test",
            selection("modules", ALWAYS),
        ),
        (
            "docs/reports/modules/aunits/report.html",
            "contract",
            selection("modules", ALWAYS),
        ),
        (
            "tests/test_root.py",
            "root-test",
            selection("modules", ALWAYS + ["tests/test_root.py"]),
        ),
        ("tests/docs/notes.md", "unclassified", selection("skip", ALWAYS)),
        ("docs/guide.md", "unclassified", selection("skip", ALWAYS)),
    ],
)
def test_individual_explanations(diagnostic, tree, path, reason, expected):
    assert diagnostic["explain"]([path], tree) == {
        "selection": expected,
        "paths": [{"path": path, "reason": reason, "selection": expected}],
    }


def test_suite_reasons_follow_selection_even_for_always_on_tests(diagnostic, tree):
    (tree / "tests/docs/test_guide.py").write_bytes(b"")
    (tree / "tests/unit/test_core.py").write_bytes(b"")
    paths = ["tests/docs/notes.md", "tests/unit/test_core.py", "tests/empty/data.yml"]
    rows = diagnostic["explain"](paths, tree)["paths"]
    assert [(row["reason"], row["selection"]) for row in rows] == [
        ("test-suite", selection("modules", ALWAYS + ["tests/docs"])),
        ("test-suite", selection("modules", ALWAYS)),
        ("unclassified", selection("skip", ALWAYS)),
    ]


def test_prefix_contract_explains_overlapping_routes(diagnostic, tree):
    (tree / "tests/reports").mkdir()
    (tree / "tests/modules/calculations").mkdir()
    path = "scripts/reports/build_calculations_report.py"
    row = diagnostic["explain"]([path], tree)["paths"][0]
    assert row["reason"] == "contract"
    assert row["selection"] == selection(
        "modules", ALWAYS + ["tests/modules/calculations", "tests/reports"]
    )


def test_mixed_input_preserves_target_and_input_order(diagnostic, tree):
    # Hand calculation: orphan/docs add no targets, zeta and alpha sort, then
    # docs and repo_structure contracts sort. Repeated alpha adds no target.
    rows = [
        (
            "src/assetutilities/zeta/code.py",
            "source-with-test-home",
            "modules",
            ALWAYS + ["tests/modules/zeta"],
        ),
        ("docs/guide.md", "unclassified", "skip", ALWAYS),
        (
            "config/repo_structure.yml",
            "contract",
            "modules",
            ALWAYS + ["tests/repo_structure"],
        ),
        (
            "src/assetutilities/orphan/code.py",
            "source-without-test-home",
            "skip",
            ALWAYS,
        ),
        (
            "tests/modules/alpha/test_code.py",
            "module-test",
            "modules",
            ALWAYS + ["tests/modules/alpha"],
        ),
        ("README.md", "contract", "modules", ALWAYS + ["tests/docs"]),
        (
            "tests/modules/alpha/test_code.py",
            "module-test",
            "modules",
            ALWAYS + ["tests/modules/alpha"],
        ),
    ]
    expected = {
        "selection": selection(
            "modules",
            ALWAYS
            + [
                "tests/modules/alpha",
                "tests/modules/zeta",
                "tests/docs",
                "tests/repo_structure",
            ],
        ),
        "paths": [
            {"path": path, "reason": reason, "selection": selection(scope, targets)}
            for path, reason, scope, targets in rows
        ],
    }
    paths = [row[0] for row in rows]
    assert diagnostic["explain"](paths, tree) == expected
    assert diagnostic["explain"](paths, tree) == expected


def test_core_does_not_hide_individual_skip(diagnostic, tree):
    assert diagnostic["explain"](["pyproject.toml", "docs/guide.md"], tree) == {
        "selection": selection("full", FULL),
        "paths": [
            {
                "path": "pyproject.toml",
                "reason": "core",
                "selection": selection("full", FULL),
            },
            {
                "path": "docs/guide.md",
                "reason": "unclassified",
                "selection": selection("skip", ALWAYS),
            },
        ],
    }


def snapshot(root):
    """Record directory entries, file bytes and modification timestamps."""
    return {
        path.relative_to(root).as_posix(): (
            path.is_dir(),
            None if path.is_dir() else path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in [root, *root.rglob("*")]
    }


def test_cli_json_is_repeatable_and_fixture_is_unchanged(tree):
    before = snapshot(tree)
    args = [
        sys.executable,
        "-B",
        str(COMMAND),
        "--root",
        str(tree),
        "src/assetutilities/orphan/code.py",
        "src/assetutilities/alpha/code.py",
    ]
    first = subprocess.run(args, cwd=tree, check=True, text=True, capture_output=True)
    second = subprocess.run(args, cwd=tree, check=True, text=True, capture_output=True)
    assert first.stderr == second.stderr == ""
    assert first.stdout == second.stdout
    assert json.loads(first.stdout) == {
        "selection": selection("modules", ALWAYS + ["tests/modules/alpha"]),
        "paths": [
            {
                "path": "src/assetutilities/orphan/code.py",
                "reason": "source-without-test-home",
                "selection": selection("skip", ALWAYS),
            },
            {
                "path": "src/assetutilities/alpha/code.py",
                "reason": "source-with-test-home",
                "selection": selection("modules", ALWAYS + ["tests/modules/alpha"]),
            },
        ],
    }
    assert snapshot(tree) == before


def test_cli_requires_changed_paths(tree):
    result = subprocess.run(
        [sys.executable, "-B", str(COMMAND), "--root", str(tree)],
        cwd=tree,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert "required" in result.stderr


def run_audit(tree, *extra):
    return subprocess.run(
        [sys.executable, "-B", str(COMMAND), "--root", str(tree), "--audit", *extra],
        cwd=tree,
        text=True,
        capture_output=True,
    )


def test_audit_fails_only_while_a_source_has_no_tests(tree):
    result = run_audit(tree)
    assert result.returncode == 1
    assert json.loads(result.stdout) == [
        {"source": "src/assetutilities/orphan/", "status": "unreachable", "targets": []}
    ]
    (tree / "tests/modules/orphan").mkdir()
    result = run_audit(tree)
    assert result.returncode == 0
    assert json.loads(result.stdout)[0]["targets"] == ["tests/modules/orphan"]


def test_audit_takes_no_paths(tree):
    result = run_audit(tree, "docs/guide.md")
    assert result.returncode == 2
    assert result.stdout == ""


def test_suffix_root_test_is_explained_in_individual_and_full_scopes(diagnostic, tree):
    for name in ("suffix_test.py", "_test.py", "test_.py"):
        (tree / "tests" / name).write_text(
            "# fixture\n", encoding="utf-8", newline="\n"
        )
        rel = f"tests/{name}"
        single = diagnostic["explain"]([rel], tree)
        assert single["paths"] == [
            {
                "path": rel,
                "reason": "root-test",
                "selection": selection("modules", ALWAYS + [rel]),
            }
        ]
    full = diagnostic["explain"](["pyproject.toml"], tree)
    for name in ("suffix_test.py", "_test.py", "test_.py"):
        assert f"tests/{name}" in full["selection"]["xdist"]


def test_routed_top_level_source_reports_missing_test_home(diagnostic, tmp_path):
    (tmp_path / "tests").mkdir()
    path = "src/assetutilities/data_inventory.py"
    without_suite = diagnostic["explain"]([path], tmp_path)["paths"][0]
    assert without_suite["reason"] == "source-without-test-home"
    assert without_suite["selection"] == selection("skip", [])

    (tmp_path / "tests/unit").mkdir()
    with_suite = diagnostic["explain"]([path], tmp_path)["paths"][0]
    assert with_suite["reason"] == "source-with-test-home"
    assert with_suite["selection"] == selection("modules", ["tests/unit"])


@pytest.mark.parametrize(
    ("root_kind", "cli_args"),
    [
        ("missing", ["--audit"]),
        ("file", ["--audit"]),
        ("empty_dir", ["--audit"]),
        ("missing", ["pyproject.toml"]),
        ("empty_dir", ["pyproject.toml"]),
    ],
)
def test_invalid_root_exits_with_usage_error_without_traceback(
    tmp_path, root_kind, cli_args
):
    if root_kind == "missing":
        root = tmp_path / "missing"
    elif root_kind == "file":
        root = tmp_path / "not_a_dir.txt"
        root.write_text("fixture", encoding="utf-8")
    else:
        root = tmp_path / "empty"
        root.mkdir()
    result = subprocess.run(
        [sys.executable, "-B", str(COMMAND), "--root", str(root), *cli_args],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert "--root" in result.stderr or "--audit" in result.stderr


def test_focused_suites_run_unconditionally_in_gates():
    """Keep diagnostic and selector regressions covered even for skip selection."""
    workflow_path = COMMAND.parents[2] / ".github/workflows/tests.yml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    gates = workflow["jobs"]["gates"]
    suites = {
        "tests/devtools/test_test_target_explain.py",
        "tests/ci/test_select_test_targets.py",
    }
    matching_steps = [
        step
        for step in gates["steps"]
        if step.get("run", "").startswith("uv run python -m pytest ")
        and suites <= set(step["run"].split())
    ]
    assert matching_steps, "Gates must run the diagnostic and selector suites"
    for node in [gates, *matching_steps]:
        assert "if" not in node, "Focused regressions must run unconditionally"
        assert not node.get("continue-on-error", False)
