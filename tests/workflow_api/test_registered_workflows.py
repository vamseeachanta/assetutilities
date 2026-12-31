# ABOUTME: Runs every registered workflow by id, from another folder (#256).
# ABOUTME: Each one must give its result and leave files outside its temporary folder alone.

import datetime
import json
import tempfile
from pathlib import Path

import numpy as np
import pytest
from assetutilities.common.reportgen import run as run_report
from assetutilities.workflow_api import run_workflow
from assetutilities.workflow_api.runner import (
    ResultLocator,
    build_cfg,
    extract_result,
    load_registry,
    lookup_row_for_cfg,
    resolve_registry_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "examples" / "workflows"
ROWS = {row["id"]: row for row in load_registry()["workflows"]}

# Workflows whose result is a part of the configuration, not a file.
IN_MEMORY = {"file_management", "yaml_utilities"}


def _files(folder):
    return {
        path: (path.stat().st_size, path.stat().st_mtime_ns)
        for path in folder.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize("workflow_id", ROWS)
def test_runs_by_id_and_writes_only_to_its_temporary_folder(
    workflow_id, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    before = _files(EXAMPLES)

    envelope = run_workflow(workflow_id)

    assert envelope.status == "ok", envelope.warnings
    assert envelope.warnings == []
    assert envelope.determinism["result_hash"]
    assert _files(EXAMPLES) == before
    assert _files(tmp_path) == {}
    if workflow_id in IN_MEMORY:
        assert envelope.result["kind"] == "in_memory"
        assert envelope.result["value"]
    else:
        assert len(envelope.result["outputs"]) == len(ROWS[workflow_id]["outputs"])
        assert all(output["size"] > 0 for output in envelope.result["outputs"])


def test_results_are_those_of_the_examples(tmp_path, monkeypatch):
    """Expected values are read by hand from the example inputs."""
    monkeypatch.chdir(tmp_path)
    resolved = run_workflow("yaml_utilities").result["value"]
    assert resolved == {"method": "placeholder", "library": "assetutilities"}

    found = run_workflow("file_management").result["value"]["input_files"]["yml"]
    assert sorted(Path(name).name for name in found) == [
        "ca_2024_report.yml",
        "us_2023_sales.yml",
    ]
    json.dumps(found)

    (combined,) = run_workflow("file_edit").result["outputs"]
    parts = sorted((EXAMPLES / "file_edit" / "input_files").iterdir())
    assert combined["relative_path"] == "../combined_doc.dat"
    assert combined["size"] == sum(part.stat().st_size for part in parts)


def test_outputs_do_not_replace_files_of_the_current_folder(tmp_path, monkeypatch):
    """A relative output name is looked up in the current folder as well."""
    monkeypatch.chdir(tmp_path)
    own = tmp_path / "input_data" / "output.xlsx"
    own.parent.mkdir()
    own.write_text("mine")
    envelope = run_workflow("excel_utilities")
    assert [o["basename"] for o in envelope.result["outputs"]] == ["output.xlsx"]
    assert own.read_text() == "mine"


@pytest.mark.parametrize("absolute", [True, False])
def test_excel_rejects_target_outside_embedded_root(tmp_path, monkeypatch, absolute):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    cfg = build_cfg(ROWS["excel_utilities"], None)
    cfg.pop("default", None)
    group = cfg["data"]["groups"][0]
    own = tmp_path / "shared.xlsx"
    own.write_bytes(b"original workbook")
    group["target"]["filename"] = str(own) if absolute else "../shared.xlsx"
    group["csvs"][0]["input"]["filename"] = str(tmp_path / "missing.csv")

    envelope = run_workflow(cfg=cfg)

    assert own.read_bytes() == b"original workbook"
    assert envelope.status == "error"
    assert "outside" in envelope.warnings[0]


@pytest.mark.parametrize("absolute", [True, False])
def test_report_rejects_target_outside_embedded_root(tmp_path, monkeypatch, absolute):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    cfg = build_cfg(ROWS["reportgen"], None)
    own = tmp_path / "own.out.md"
    own.write_bytes(b"original report")
    cfg["report_details"].update(
        timestamped_filename=False,
        target_file_stub=str(tmp_path / "own") if absolute else "../../own",
    )

    envelope = run_workflow(cfg=cfg)

    assert own.read_bytes() == b"original report"
    assert envelope.status == "error"
    assert "outside" in envelope.warnings[0]


@pytest.mark.parametrize("extension", ["md", "html", "docx"])
def test_embedded_report_hard_link_preserves_both_names(tmp_path, extension):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"original report")
    target = root / f"hard.out.{extension}"
    target.hardlink_to(outside)
    cfg = build_cfg(ROWS["reportgen"], None)
    cfg["Analysis"] = dict(embed=True, analysis_root_folder=root, result_folder=root)
    cfg["report_details"].update(
        timestamped_filename=False,
        target_file_stub="hard",
        target_report_type=extension,
    )

    with pytest.raises(ValueError, match="hard link"):
        run_report(cfg)
    assert outside.read_bytes() == b"original report"
    assert target.samefile(outside)


@pytest.mark.parametrize(
    "stub",
    [
        None,
        float("nan"),
        True,
        np.bool_(False),
        np.int32(3),
        np.ma.masked,
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-30"),
        datetime.datetime(2026, 12, 30),
        datetime.time(12),
        datetime.timedelta(days=1),
        1 + 2j,
        "",
        "   ",
        "bad\x00name",
    ],
)
def test_embedded_report_rejects_invalid_stub(tmp_path, stub):
    cfg = build_cfg(ROWS["reportgen"], None)
    cfg["Analysis"] = dict(
        embed=True, analysis_root_folder=tmp_path, result_folder=tmp_path
    )
    cfg["report_details"].update(timestamped_filename=False, target_file_stub=stub)
    with pytest.raises(ValueError, match="target_file_stub"):
        run_report(cfg)
    assert not list(tmp_path.iterdir())


class TestBuildCfg:
    def test_inputs_beside_the_example_and_in_the_repository(self):
        excel = build_cfg(resolve_registry_row("excel_utilities"), None)
        (group,) = excel["data"]["groups"]
        folder = EXAMPLES / "excel_utilities" / "input_data"
        assert group["target"] == {
            "template": str(folder / "template.xlsx"),
            "filename": "input_data/output.xlsx",
        }
        pdf = build_cfg(resolve_registry_row("edit_pdf"), None)
        assert pdf["files"][0]["io"] == str(EXAMPLES / "read_pdf/data/sample.pdf")

    def test_words_that_are_also_folder_names_stay_words(self):
        """The zip example has the folders yml and csv, and the extensions too."""
        cfg = build_cfg(resolve_registry_row("zip_utilities"), None)
        folder = EXAMPLES / "zip_utilities"
        assert cfg["file_management"]["input_directory"] == str(folder / "yml")
        assert cfg["analysis"]["input_directory"] == str(folder / "csv")
        assert cfg["file_management"]["filename"]["extension"] == ["yml"]
        assert cfg["analysis"]["filename"]["extension"] == ["csv"]

    def test_caller_paths_are_not_changed(self):
        params = {"csv_utilities": {"input_file": "mine.csv"}}
        cfg = build_cfg(resolve_registry_row("csv_utilities"), params)
        assert cfg["csv_utilities"]["input_file"] == "mine.csv"


def test_rows_with_one_basename_are_told_apart_by_their_result():
    plot = {"basename": "yaml_utilities", "plot_yml_data": {"flag": True}}
    assert lookup_row_for_cfg(plot)["id"] == "yaml_to_plot"
    assert lookup_row_for_cfg({**plot, "placeholder_tests": {}})["id"] == "yaml_utilities"


def test_files_outside_the_result_folder_are_found_on_request(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    (results / "run.yml").write_text("Analysis: {}\n")  # the saved configuration
    (results / "a.csv").write_text("1")
    (tmp_path / "b.dat").write_text("22")
    cfg = {"Analysis": {"result_folder": str(results), "file_name": "run"}}

    payload, _ = extract_result(cfg, ResultLocator(), str(tmp_path))
    assert [o["relative_path"] for o in payload["outputs"]] == ["a.csv"]

    payload, _ = extract_result(cfg, ResultLocator(), str(tmp_path), include_root=True)
    assert [o["relative_path"] for o in payload["outputs"]] == ["../b.dat", "a.csv"]
