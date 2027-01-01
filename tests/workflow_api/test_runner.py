# ABOUTME: Tests for run_workflow + ResultLocator + extract_result (#3282).
# ABOUTME: Engine-backed tests consume the #3297 embed path (engine(embed=True)).
"""Runner, locator, registry, and side-effect-freeness tests.

Engine-backed tests call the #3297 embed path. They run from the repo root
(the data_exploration example reads csv paths relative to cwd).
"""

from __future__ import annotations

import copy
import hashlib
import tempfile
import types
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

from assetutilities.workflow_api import (
    ResultEnvelope,
    ResultLocator,
    build_cfg,
    run_workflow,
)
from assetutilities.workflow_api import runner as runner_mod
from assetutilities.workflow_api.runner import (
    extract_result,
    load_registry,
    resolve_registry_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_DIR = REPO_ROOT / "examples" / "workflows" / "data_exploration"


def _snapshot(path: Path) -> dict:
    snap = {}
    for p in sorted(path.rglob("*")):
        st = p.stat()
        snap[str(p)] = (p.is_dir(), st.st_size if p.is_file() else 0, st.st_mtime_ns)
    return snap


def _run_in_own_temp_root(tmp_path: Path, monkeypatch):
    """Run data_exploration with the stdlib temp dir pointed at a per-test root.

    Returns ``(env, temp_root, created, leftover)``: ``created`` lists the
    ``auwf_`` roots this call made, ``leftover`` the ``auwf_`` entries still in
    the per-test root afterwards. Listing the shared system temp dir instead
    also sees the live roots of concurrent runs (other xdist workers, other
    jobs on the same host), which made the old check fail at random.
    """
    temp_root = tmp_path / "tempdir"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    created: list[str] = []
    real_mkdtemp = tempfile.mkdtemp

    def _recording_mkdtemp(*args, **kwargs):
        path = real_mkdtemp(*args, **kwargs)
        if Path(path).name.startswith("auwf_"):
            created.append(path)
        return path

    monkeypatch.setattr(tempfile, "mkdtemp", _recording_mkdtemp)
    env = run_workflow("data_exploration")
    leftover = sorted(p.name for p in temp_root.iterdir() if p.name.startswith("auwf_"))
    return env, temp_root, created, leftover


def test_snapshot_detects_empty_output_directories(tmp_path):
    before = _snapshot(tmp_path)
    (tmp_path / "logs").mkdir()
    assert _snapshot(tmp_path) != before


# --- registry / schema (no engine) -----------------------------------------


def test_registry_schema_v2_invocation_and_optional_result():
    reg = load_registry()
    assert reg["schema_version"] == 2
    assert reg["invocation"] == "uv run python -m assetutilities {input}"
    assert len(reg["workflows"]) == 15
    de = resolve_registry_row("data_exploration")
    assert de["result"]["kind"] == "files"


def test_build_cfg_merges_params_over_example():
    row = resolve_registry_row("data_exploration")
    cfg = build_cfg(row, {"type": {"df_basic_statistics": {"flag": False}}})
    assert cfg["basename"] == "data_exploration"
    # params win over the example value (which was flag: True)
    assert cfg["type"]["df_basic_statistics"]["flag"] is False
    # untouched example keys survive
    assert cfg["data"]["type"] == "csv"


def test_build_cfg_resolves_plot_sources_against_example():
    cfg = build_cfg(resolve_registry_row("yaml_to_plot"), None)
    group = cfg["data"]["groups_key_chain"][0]
    expected = REPO_ROOT / "examples/workflows/yaml_to_plot/data/linear_response.yml"
    assert group["x"][0]["file_name"] == str(expected)
    assert group["y"][0]["file_name"] == str(expected)


@pytest.mark.parametrize("absolute", [False, True])
def test_build_cfg_preserves_caller_plot_source_overrides(tmp_path, absolute):
    source = str(tmp_path / "custom.yml") if absolute else "custom.yml"
    params = {"data": {"groups_key_chain": [{"x": [{"file_name": source}], "y": []}]}}
    before = copy.deepcopy(params)
    cfg = build_cfg(resolve_registry_row("yaml_to_plot"), params)
    assert cfg["data"]["groups_key_chain"][0]["x"][0]["file_name"] == source
    assert params == before


# --- locator unit (no engine) ----------------------------------------------


def test_locator_from_row_defaults_to_files():
    assert ResultLocator.from_row(None).kind == "files"
    assert (
        ResultLocator.from_row({"result": {"kind": "in_memory", "key": "k"}}).kind
        == "in_memory"
    )


def test_locator_in_memory_missing_key_warns_not_silent():
    loc = ResultLocator(kind="in_memory", key="absent_key")
    payload, warns = extract_result({"basename": "x"}, loc, "/nonexistent")
    assert payload["value"] is None
    assert warns and "absent_key" in warns[0]


def test_locator_files_emits_no_files_warns(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    cfg_base = {"Analysis": {"result_folder": str(results), "file_name": "x"}}
    payload, warns = extract_result(
        cfg_base, ResultLocator(kind="files"), str(tmp_path)
    )
    assert payload == {"kind": "files", "outputs": []}
    assert warns and "no files" in warns[0]


def test_extract_result_excludes_cfg_dump(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    (results / "data_exploration_FST1.csv").write_text("a,b\n1,2\n")
    (results / "data_exploration.yml").write_text("Analysis: {}\n")  # the save_cfg dump
    cfg_base = {
        "Analysis": {"result_folder": str(results), "file_name": "data_exploration"}
    }
    payload, _ = extract_result(cfg_base, ResultLocator(kind="files"), str(tmp_path))
    names = {f["basename"] for f in payload["outputs"]}
    assert names == {"data_exploration_FST1.csv"}
    assert "data_exploration.yml" not in names


def test_extract_result_includes_declared_plot_directory(tmp_path):
    results = tmp_path / "results"
    plots = results / "Plot"
    plots.mkdir(parents=True)
    content = b"<html><body>plot</body></html>"
    (plots / "response.html").write_bytes(content)
    (results / "summary.csv").write_text("x,y\n0,1\n")
    (results / "response.yml").write_text("Analysis: {}\n")
    cfg = {
        "Analysis": {
            "result_folder": str(results),
            "result_plot_folder": str(plots),
            "file_name": "response",
        }
    }
    payload, warnings = extract_result(cfg, ResultLocator(), str(tmp_path))
    assert warnings == []
    outputs = {item["basename"]: item for item in payload["outputs"]}
    assert set(outputs) == {"summary.csv", "response.html"}
    assert outputs["response.html"] == {
        "basename": "response.html",
        "relative_path": "Plot/response.html",
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
    }


# --- error envelopes (no engine) -------------------------------------------


def test_run_workflow_unknown_id_error_envelope():
    env = run_workflow("nope_not_a_workflow")
    assert isinstance(env, ResultEnvelope)
    assert env.status == "error"
    assert env.warnings and "nope_not_a_workflow" in env.warnings[0]
    assert env.determinism["result_hash"] is None


# --- engine-backed (embed path) --------------------------------------------


def test_run_yaml_to_plot_by_id_without_overrides():
    env = run_workflow("yaml_to_plot")
    assert env.status == "ok", env.warnings
    assert len(env.result["outputs"]) == 1


def test_run_yaml_to_plot_returns_actual_artifact_metadata(tmp_path, monkeypatch):
    """Hash the real HTML; runtime metadata prevents identical repeated output."""
    monkeypatch.chdir(tmp_path)
    source = REPO_ROOT / "examples/workflows/yaml_to_plot/data/linear_response.yml"
    group = {
        axis: [
            {"file_name": str(source), "key_chain": ["response", "samples", 0, axis]}
        ]
        for axis in ("x", "y")
    }
    params = {"data": {"groups_key_chain": [group]}}
    expected, roots = [], []
    original = runner_mod.extract_result
    before = _snapshot(REPO_ROOT / "examples/workflows/yaml_to_plot")
    cwd_before = _snapshot(tmp_path)
    logs_before = (REPO_ROOT / "logs").exists()
    log_contents_before = _snapshot(REPO_ROOT / "logs")

    def capture(cfg, locator, root, **options):
        roots.append(Path(root))
        paths = list(Path(root).rglob("*.html"))
        assert len(paths) == 1
        plot_path = paths[0]
        content = plot_path.read_bytes()
        relative_path = plot_path.relative_to(cfg["Analysis"]["result_folder"])
        expected.append(
            {
                "basename": plot_path.name,
                "relative_path": relative_path.as_posix(),
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
        )
        return original(cfg, locator, root, **options)

    monkeypatch.setattr(runner_mod, "extract_result", capture)
    env = run_workflow("yaml_to_plot", params=params, verify_reproducible=True)
    assert env.status == "ok", env.warnings
    assert env.result == {"kind": "files", "outputs": expected[:1]}
    assert len(expected) == 2 and expected[0]["sha256"] != expected[1]["sha256"]
    assert env.determinism["reproducible"] is False
    assert env.warnings == []
    assert roots and all(not root.exists() for root in roots)
    assert _snapshot(REPO_ROOT / "examples/workflows/yaml_to_plot") == before
    assert _snapshot(tmp_path) == cwd_before
    assert (REPO_ROOT / "logs").exists() == logs_before
    assert _snapshot(REPO_ROOT / "logs") == log_contents_before


def test_run_workflow_by_id_returns_envelope():
    env = run_workflow("data_exploration")
    assert env.status == "ok", env.warnings
    assert env.result["kind"] == "files"
    names = sorted(f["basename"] for f in env.result["outputs"])
    assert names == ["data_exploration_FST1.csv", "data_exploration_FST2.csv"]
    assert env.provenance["input_hash"]
    assert env.determinism["result_hash"]
    assert env.determinism["reproducible"] is None  # default unchecked


def test_extract_result_globs_injected_root_real_filenames():
    # The emitted names are the cfg-derived data_exploration_*.csv, NOT the
    # registry's documentary input_FST*.csv, and the cfg-dump is excluded.
    env = run_workflow("data_exploration")
    names = {f["basename"] for f in env.result["outputs"]}
    assert all(n.startswith("data_exploration_") and n.endswith(".csv") for n in names)
    assert "data_exploration.yml" not in names
    assert not any(n.startswith("input_") for n in names)


def test_run_workflow_writes_nothing_outside_tempdir(tmp_path, monkeypatch):
    before = _snapshot(EXAMPLE_DIR)
    cwd_logs_before = (REPO_ROOT / "logs").exists()
    env, temp_root, created, leftover = _run_in_own_temp_root(tmp_path, monkeypatch)
    after = _snapshot(EXAMPLE_DIR)
    assert env.status == "ok", env.warnings
    assert before == after, "embed run mutated the repo example dir"
    assert not (EXAMPLE_DIR / "results").exists()
    # No new logs dir under the repo root from this call.
    assert (REPO_ROOT / "logs").exists() == cwd_logs_before
    # The check observes this call's own temp roots, not an empty directory.
    assert created, "run_workflow made no auwf_ temp root under the per-test temp dir"
    assert all(Path(p).parent == temp_root for p in created), created
    # No stray temp roots left behind.
    assert leftover == [], f"tempdirs not cleaned: {leftover}"


def test_tempdir_check_ignores_concurrent_runs_roots(tmp_path, monkeypatch):
    # A concurrent run (another xdist worker or job) holds a live auwf_ root
    # in the shared system temp dir while this call runs; it is not this
    # call's leftover and must not fail the check.
    foreign = Path(tempfile.mkdtemp(prefix="auwf_", dir=tempfile.gettempdir()))
    try:
        test_run_workflow_writes_nothing_outside_tempdir(tmp_path, monkeypatch)
    finally:
        foreign.rmdir()


def test_tempdir_check_detects_own_leftover_root(tmp_path, monkeypatch):
    # The per-test check still catches a real leak: with the runner's
    # cleanup disabled, its own root is reported.
    monkeypatch.setattr(
        runner_mod, "shutil", types.SimpleNamespace(rmtree=lambda *a, **k: None)
    )
    env, _, created, leftover = _run_in_own_temp_root(tmp_path, monkeypatch)
    assert env.status == "ok", env.warnings
    assert created
    assert leftover == sorted(Path(p).name for p in created)


def test_reproducible_computed_true_on_double_run():
    env = run_workflow("data_exploration", verify_reproducible=True)
    assert env.status == "ok", env.warnings
    assert env.determinism["reproducible"] is True


@pytest.mark.parametrize(
    "workflow, key", [("yaml_utilities", "placeholder_tests"), ("file_management", "file_management")]
)
def test_in_memory_workflow_verifies_unquoted_date(workflow, key):
    params = yaml.safe_load(f"{key}:\n  run_date: 2026-01-01\n")
    env = run_workflow(workflow, params=params, verify_reproducible=True)
    assert env.status == "ok", env.warnings
    assert env.result["value"]["run_date"] == date(2026, 1, 1)
    mapping = run_workflow(
        workflow,
        params={key: {"run_date": {"__date__": "2026-01-01"}}},
        verify_reproducible=True,
    )
    assert mapping.status == "ok", mapping.warnings
    assert env.determinism["result_hash"] != mapping.determinism["result_hash"]
    assert env.determinism["result_hash"]
    assert env.determinism["reproducible"] is True


@pytest.mark.parametrize("frame", [
    pd.DataFrame({"bin": pd.cut([1, 2, 3], [0, 2, 4])}),
    pd.DataFrame({"month": pd.period_range("2026-01", periods=2, freq="M")}),
], ids=["bins", "months"])
def test_in_memory_workflow_verifies_pandas_frame(frame):
    env = run_workflow(
        "yaml_utilities", params={"placeholder_tests": {"data": frame}}, verify_reproducible=True
    )
    assert env.status == "ok", env.warnings
    assert env.determinism["result_hash"]
    assert env.determinism["reproducible"] is True


def test_full_cfg_runs_without_the_registry_file(tmp_path, monkeypatch):
    """An in-memory cfg must not need the registry file."""
    row = runner_mod.resolve_registry_row("data_exploration")
    cfg = runner_mod.build_cfg(row, None)
    monkeypatch.setattr(runner_mod, "_repo_root", lambda: tmp_path)
    envelope = runner_mod.run_workflow(cfg=cfg)
    assert envelope.status == "ok", envelope.warnings
    assert envelope.result["outputs"]
    assert runner_mod.run_workflow("data_exploration").status == "error"
