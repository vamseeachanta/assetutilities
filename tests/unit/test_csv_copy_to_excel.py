# ABOUTME: Tests for copying CSV files into Excel workbooks, one after another and in parallel.
# ABOUTME: Every workbook is written to a temporary folder; the tracked inputs are only read.

import copy
import shutil
import time
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
import yaml
from assetutilities.engine import engine
from assetutilities.modules.excel_utilities import (
    ExcelUtilities,
    ExcelUtilitiesParallel,
)
from assetutilities.modules.excel_utilities.excel_utilities_parallel import (
    ParallelProcessingConfig,
)

# Kept here because tests/modules/excel_utilities is not collected on Linux.
HERE = Path(__file__).parents[1] / "modules" / "excel_utilities"


def _workbook(path, **sheets):
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(path)


def _rows(path, sheet):
    book = openpyxl.load_workbook(path)
    try:
        return [
            list(row)
            for row in book[sheet].iter_rows(values_only=True)
            if any(value is not None for value in row)
        ]
    finally:
        book.close()


def _csv(folder, name, values):
    pd.DataFrame({"name": [name] * len(values), "value": values}).to_csv(
        folder / f"{name}.csv", index=False
    )
    return [["name", "value"], *[[name, value] for value in values]]


def _group(csv, target, sheet):
    return {
        "input": {"filename": f"{csv}.csv"},
        "target": {"filename": target, "sheet_name": sheet},
    }


def _cfg(folder, groups, **parallel):
    return {
        "task": "csv_copy_to_excel",
        "data": {"groups": groups},
        "parallel_processing": parallel,
        "Analysis": {"analysis_root_folder": str(folder)},
    }


def test_engine_copies_each_csv_to_its_sheet_and_keeps_the_template(tmp_path):
    shutil.copytree(HERE / "input_data", tmp_path / "input_data")
    template = tmp_path / "input_data" / "target1.xlsx"
    before = template.read_bytes()
    cfg = yaml.safe_load((HERE / "copy_csv_to_excel.yml").read_text(encoding="utf-8"))
    run_file = tmp_path / "copy_csv_to_excel.yml"
    run_file.write_text(yaml.safe_dump(cfg), encoding="utf-8")

    engine(str(run_file))

    target = tmp_path / "input_data" / "target_output.xlsx"
    for name in ("inputs", "results"):
        source = pd.read_csv(tmp_path / "input_data" / f"{name}.csv")
        written = pd.read_excel(target, sheet_name=name)[list(source.columns)]
        pd.testing.assert_frame_equal(
            written.iloc[: len(source)], source, check_dtype=False
        )
    assert template.read_bytes() == before


def test_sequential_copy_replaces_old_values_and_leaves_other_sheets(tmp_path):
    new = _csv(tmp_path, "new", [1, 2])
    _workbook(tmp_path / "t.xlsx", data=[["old"] * 4] * 6, notes=[["keep"]])
    cfg = _cfg(tmp_path, [])
    cfg["data"]["groups"] = [
        {
            "target": {"template": "t.xlsx", "filename": "out.xlsx"},
            "csvs": [
                {"input": {"filename": "new.csv"}, "target": {"sheet_name": "data"}},
                {"input": {"filename": "new.csv"}, "target": {"sheet_name": "extra"}},
            ],
        }
    ]
    ExcelUtilities().excel_utility_router(cfg)
    assert _rows(tmp_path / "out.xlsx", "data") == new
    assert _rows(tmp_path / "out.xlsx", "extra") == new
    assert _rows(tmp_path / "out.xlsx", "notes") == [["keep"]]


def test_sequential_copy_reports_missing_csv_after_other_groups(tmp_path):
    new = _csv(tmp_path, "new", [1])
    _workbook(tmp_path / "t.xlsx", data=[["old"]])
    csvs = [
        {"input": {"filename": "absent.csv"}, "target": {"sheet_name": "data"}},
        {"input": {"filename": "new.csv"}, "target": {"sheet_name": "data"}},
    ]
    cfg = _cfg(tmp_path, [])
    cfg["data"]["groups"] = [
        {"target": {"template": "t.xlsx", "filename": "bad.xlsx"}, "csvs": csvs},
        {"target": {"template": "t.xlsx", "filename": "good.xlsx"}, "csvs": csvs[1:]},
    ]
    with pytest.raises(FileNotFoundError, match="absent.csv"):
        ExcelUtilities().excel_utility_router(cfg)
    assert not (tmp_path / "bad.xlsx").exists()
    assert _rows(tmp_path / "good.xlsx", "data") == new


@pytest.mark.parametrize("enabled", [True, False])
def test_groups_that_share_a_workbook_all_arrive(tmp_path, monkeypatch, enabled):
    # Each thread saves the whole workbook, so without an order the last one wins.
    real_load = openpyxl.load_workbook

    def slow_load(*args, **kwargs):
        book = real_load(*args, **kwargs)
        time.sleep(0.05)
        return book

    monkeypatch.setattr(openpyxl, "load_workbook", slow_load)
    expected, groups = {}, []
    for index in range(6):
        expected[f"s{index}"] = _csv(tmp_path, f"c{index}", [index, index + 1])
        # One file, named in two ways.
        target = "one.xlsx" if index % 2 else str(tmp_path / "one.xlsx")
        groups.append(_group(f"c{index}", target, f"s{index}"))

    cfg = _cfg(tmp_path, groups, enabled=enabled)
    result = ExcelUtilitiesParallel().excel_utility_router(cfg)

    assert [r["success"] for r in result["processing_results"]] == [True] * 6
    assert [r["group"] for r in result["processing_results"]] == groups
    assert {s: _rows(tmp_path / "one.xlsx", s) for s in expected} == expected


def test_parallel_and_sequential_give_the_same_workbooks(tmp_path):
    content = {}
    for mode in (True, False):
        folder = tmp_path / str(mode)
        folder.mkdir()
        groups = []
        for index in range(4):
            _csv(folder, f"c{index}", [index])
            groups.append(_group(f"c{index}", f"t{index}.xlsx", "data"))
        ExcelUtilitiesParallel().excel_utility_router(
            _cfg(folder, groups, enabled=mode)
        )
        content[mode] = [_rows(folder / f"t{i}.xlsx", "data") for i in range(4)]
    assert content[True] == content[False]
    assert content[True][3] == [["name", "value"], ["c3", 3]]


def test_failed_groups_are_reported_and_do_not_stop_the_others(tmp_path):
    good = _csv(tmp_path, "good", [5])
    _workbook(tmp_path / "stale.xlsx", data=[["old"]])
    (tmp_path / "broken.xlsx").write_text("not a workbook")
    groups = [
        _group("absent", "stale.xlsx", "data"),
        _group("good", "ok.xlsx", "data"),
        _group("good", "broken.xlsx", "data"),
        {"input": {"filename": "good.csv"}, "target": {}},
        {"input": {}, "target": {"filename": "no_input.xlsx"}},
    ]
    cfg = _cfg(tmp_path, copy.deepcopy(groups))
    results = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(cfg)[
        "processing_results"
    ]
    assert [r["success"] for r in results] == [False, True, False, False, False]
    assert "not found" in results[0]["message"]
    assert "Error processing group" in results[2]["message"]
    assert results[3]["message"] == "No target filename specified"
    assert "No input CSV specified" in results[4]["message"]
    assert _rows(tmp_path / "stale.xlsx", "data") == [["old"]]
    assert _rows(tmp_path / "ok.xlsx", "data") == good


def test_no_groups_returns_the_configuration_unchanged(tmp_path):
    cfg = _cfg(tmp_path, [])
    assert "processing_results" not in ExcelUtilitiesParallel().excel_utility_router(cfg)


@pytest.mark.parametrize(
    ("tasks", "kind", "expected"),
    [(3, "io_bound", 3), (100, "io_bound", 8), (0, "io_bound", 8), (5, "cpu_bound", 4)],
)
def test_worker_count_is_limited_by_tasks_and_kind(monkeypatch, tasks, kind, expected):
    monkeypatch.setattr("multiprocessing.cpu_count", lambda: 4)
    assert ParallelProcessingConfig.get_optimal_workers(tasks, kind) == expected


@pytest.mark.parametrize("missing", [True, False])
def test_sequential_failed_second_csv_preserves_report(tmp_path, missing):
    report = tmp_path / "report.xlsx"
    _workbook(report, data=[[55]])
    before = report.read_bytes()
    _workbook(tmp_path / "template.xlsx", data=[["template"]])
    _csv(tmp_path, "first", [10])
    group = {
        "target": {"template": "template.xlsx", "filename": report.name},
        "csvs": [_group("first", report.name, "data"), _group("bad", report.name, "other")],
    }
    cfg = _cfg(tmp_path, [group])
    if missing:
        with pytest.raises(FileNotFoundError, match="bad.csv"):
            ExcelUtilities().csv_copy_to_excel(cfg)
    else:
        (tmp_path / "bad.csv").touch()
        with pytest.raises(pd.errors.EmptyDataError):
            ExcelUtilities().csv_copy_to_excel(cfg)
    assert report.read_bytes() == before


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("merged", [False, True])
def test_replacement_clears_old_rows_and_columns(tmp_path, parallel, merged):
    path = tmp_path / "report.xlsx"
    book = openpyxl.Workbook()
    book.active.title = "data"
    book.active["A1001"] = 90
    if merged:
        book.active.merge_cells("A1001:B1001")
    book.active["CA2"] = 50
    book.active["CB1"] = "Total kN"
    book.active["CC1"] = "=SUM(A2:A1000)"
    book.save(path)
    (tmp_path / "new.csv").write_text("kN\n10\n")
    csv = _group("new", path.name, "data")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        assert result["processing_results"][0]["success"]
    else:
        group = {"target": {"template": path.name, "filename": "out.xlsx"}, "csvs": [csv]}
        ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
        path = tmp_path / "out.xlsx"
    sheet = openpyxl.load_workbook(path)["data"]
    assert sum(c.value or 0 for c in sheet["A"][1:]) == 10
    assert sheet["CA2"].value is None
    assert sheet["CB1"].value == "Total kN"
    assert sheet["CC1"].value == "=SUM(A2:A1000)"


def test_merged_heading_survives_import(tmp_path):
    book = openpyxl.Workbook()
    book.active.merge_cells("B1:C1")
    book.active["B1"] = "Heading"
    book.save(tmp_path / "template.xlsx")
    (tmp_path / "new.csv").write_text("kN\n10\n")
    group = {
        "target": {"template": "template.xlsx", "filename": "out.xlsx"},
        "csvs": [_group("new", "out.xlsx", "Sheet")],
    }
    ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    sheet = openpyxl.load_workbook(tmp_path / "out.xlsx").active
    assert [sheet["A1"].value, sheet["A2"].value] == ["kN", 10]
    assert "B1:C1" in sheet.merged_cells and sheet["B1"].value == "Heading"


def test_missing_csv_preserves_successful_group_and_notes(tmp_path):
    path = tmp_path / "multi.xlsx"
    _workbook(path, notes=[["keep"]])
    new = _csv(tmp_path, "new", [10])
    groups = [_group("new", path.name, "data"), _group("absent", path.name, "other")]
    cfg = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, groups))
    assert [r["success"] for r in cfg["processing_results"]] == [True, False]
    assert _rows(path, "data") == new
    assert _rows(path, "notes") == [["keep"]]


def test_failed_excel_write_preserves_original(tmp_path):
    path = tmp_path / "report.xlsx"
    _workbook(path, data=[["kN"], [123]])
    before = path.read_bytes()
    (tmp_path / "bad.csv").write_text("kN\nabc\x0bdef\n")
    cfg = _cfg(tmp_path, [_group("bad", path.name, "data")])
    result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(cfg)
    assert not result["processing_results"][0]["success"]
    assert path.read_bytes() == before


@pytest.mark.parametrize("template", ["", "   ", None, "absent.xlsx", "SAME"])
def test_bad_template_never_replaces_the_report(tmp_path, template):
    report = tmp_path / "report.xlsx"
    _workbook(report, Loads=[[90]], Summary=[["=Loads!A1"]])
    before = report.read_bytes()
    _csv(tmp_path, "new", [10])
    group = {
        "target": {
            "template": report.name if template == "SAME" else template,
            "filename": report.name,
        },
        "csvs": [_group("new", report.name, "Loads")],
    }
    with pytest.raises((ValueError, FileNotFoundError, shutil.SameFileError)):
        ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    assert report.read_bytes() == before


@pytest.mark.parametrize("parallel", [False, True])
def test_sheet_name_in_other_case_replaces_the_existing_sheet(tmp_path, parallel):
    path = tmp_path / "report.xlsx"
    _workbook(path, Loads=[["kN"], [90]], Summary=[["=Loads!A2"]])
    (tmp_path / "new.csv").write_text("kN\n10\n")
    csv = _group("new", path.name, "loads")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        assert result["processing_results"][0]["success"]
    else:
        _workbook(tmp_path / "template.xlsx", Loads=[["kN"], [90]], Summary=[["x"]])
        group = {"target": {"template": "template.xlsx", "filename": path.name}, "csvs": [csv]}
        ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["Loads", "Summary"]
    assert book["Loads"]["A2"].value == 10


@pytest.mark.parametrize("parallel", [False, True])
def test_merged_result_is_cleared_but_heading_survives(tmp_path, parallel):
    report = tmp_path / "report.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Loads"
    sheet["A2"] = 90
    sheet.merge_cells("A3:B3")
    sheet["A3"] = "PASS"
    sheet.merge_cells("D1:E1")
    sheet["D1"] = "Heading"
    formula = '=IF(Loads!A3="PASS","PASS","CHECK")'
    book.create_sheet("Summary")["A1"] = formula
    book.save(report)
    (tmp_path / "new.csv").write_text("kN\n10\n")
    csv = _group("new", report.name, "Loads")
    if parallel:
        cfg = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        assert cfg["processing_results"][0]["success"]
    else:
        group = {"target": {"template": report.name, "filename": "out.xlsx"}, "csvs": [csv]}
        ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
        report = tmp_path / "out.xlsx"
    result = openpyxl.load_workbook(report)
    loads = result["Loads"]
    assert loads["A2"].value == 10
    assert loads["A3"].value is None
    assert "A3:B3" in loads.merged_cells
    assert "D1:E1" in loads.merged_cells and loads["D1"].value == "Heading"
    assert result["Summary"]["A1"].value == formula


def test_path_template_imports_readings_and_blank_columns(tmp_path):
    template = tmp_path / "s.xlsx"
    report = tmp_path / "out.xlsx"
    _workbook(template, Loads=[["old"], [90, 80, 70]], Notes=[["keep"]])
    _workbook(report, Loads=[["old"], [90]])
    before = template.read_bytes()
    (tmp_path / "new.csv").write_text("kN,missing,last\n10,,NaN\nNaN,,30\n")
    group = {
        "target": {"template": template, "filename": report.name},
        "csvs": [_group("new", report.name, "Loads")],
    }
    ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    assert _rows(report, "Loads") == [
        ["kN", "missing", "last"], [10, None, None], [None, None, 30]
    ]
    assert _rows(report, "Notes") == [["keep"]]
    assert template.read_bytes() == before


@pytest.mark.parametrize("parallel", [False, True])
def test_csv_keeps_template_calculations_and_notes(tmp_path, parallel):
    path = tmp_path / "report.xlsx"
    book = openpyxl.Workbook()
    loads = book.active
    loads.title = "Loads"
    loads["CA1"] = "Factored kN"
    loads["CA2"] = "=2*A2"
    loads["CB2"] = "Manual note"
    loads["CC2"] = True
    loads["A1001"] = "=SUM(A2:A1000)"
    formula = '=IF(Loads!CA2>15,"FAIL","PASS")'
    book.create_sheet("Summary")["A1"] = formula
    book.save(path)
    (tmp_path / "new.csv").write_text("kN\n10\n")
    csv = _group("new", path.name, "Loads")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        assert result["processing_results"][0]["success"]
    else:
        group = {"target": {"template": path.name, "filename": "out.xlsx"}, "csvs": [csv]}
        ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
        path = tmp_path / "out.xlsx"
    output = openpyxl.load_workbook(path)
    loads = output["Loads"]
    assert loads["CA2"].value == "=2*A2"
    assert 2 * loads["A2"].value == 20 > 15
    assert loads["A1001"].value == "=SUM(A2:A1000)"
    assert loads["CB2"].value == "Manual note"
    assert loads["CC2"].value is True
    assert output["Summary"]["A1"].value == formula


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("reference", ["Loads!D1", "'loads'!$D$1", "C1:E1", None])
def test_csv_refuses_ambiguous_merged_status(tmp_path, parallel, reference):
    path = tmp_path / "report.xlsx"
    book = openpyxl.Workbook()
    loads = book.active
    loads.title = "Loads"
    loads["A2"] = 10
    loads.merge_cells("D1:E1")
    loads["D1"] = "PASS"
    if reference == "C1:E1":
        loads["A1001"] = '=COUNTIF(C1:E1,"PASS")'
    else:
        if reference in ("Loads!D1", None):
            loads["C1"] = "Status"
        if reference:
            book.create_sheet("Summary")["A1"] = f'=IF({reference}="PASS","PASS","CHECK")'
    book.save(path)
    before = path.read_bytes()
    (tmp_path / "new.csv").write_text("kN\n90\n")
    csv = _group("new", path.name, "Loads")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        assert not result["processing_results"][0]["success"]
        assert "D1" in result["processing_results"][0]["message"]
    else:
        group = {"target": {"template": path.name, "filename": "out.xlsx"}, "csvs": [csv]}
        with pytest.raises(ValueError, match="D1"):
            ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
        assert not (tmp_path / "out.xlsx").exists()
    assert path.read_bytes() == before


def test_blank_sheet_name_preserves_the_template(tmp_path):
    report = tmp_path / "report.xlsx"
    _workbook(report, Loads=[[10]])
    before = report.read_bytes()
    _csv(tmp_path, "new", [90])
    cfg = _cfg(tmp_path, [_group("new", report.name, "   ")])
    result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(cfg)
    assert not result["processing_results"][0]["success"]
    assert report.read_bytes() == before
