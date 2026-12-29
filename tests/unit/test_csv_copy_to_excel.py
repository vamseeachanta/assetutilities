# ABOUTME: Tests for copying CSV files into Excel workbooks, one after another and in parallel.
# ABOUTME: Every workbook is written to a temporary folder; the tracked inputs are only read.

import copy
import datetime
import shutil
import time
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import pytest
import yaml
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import Table

from assetutilities.engine import engine
from assetutilities.modules.excel_utilities import (
    ExcelUtilities,
    ExcelUtilitiesParallel,
)
from assetutilities.modules.excel_utilities._workbooks import _formula_ranges, _staged_output, import_csv_sheets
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


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("case,address", [
    ("factor", "CA2"), ("limit", "B1002"), ("whole column", "A1001"), ("table", "CA2"),
    ("workbook name", "D1"), ("local name", "D1"), ("array", "D1"),
    ("reversed range", "B1002"),
])
def test_csv_refuses_to_change_formula_inputs(tmp_path, parallel, case, address):
    book = openpyxl.Workbook()
    loads = book.active
    loads.title = "Loads"
    loads["A2"] = 90
    summary = book.create_sheet("Summary")
    if case == "factor":
        loads["CA1"], loads["CA2"] = "Load factor", 2
        loads["CB2"] = "=CA2*A2"
        summary["A1"] = '=IF(Loads!CB2>15,"FAIL","PASS")'
    elif case == "limit":
        loads["B1002"] = 25
        summary["A1"] = '=IF(MAX(Loads!A2:A1000)>Loads!$B$1002,"FAIL","PASS")'
    elif case == "reversed range":
        loads["B1002"] = 25
        summary["A1"] = "=MAX(Loads!C1003:A1001)"
    elif case == "whole column":
        loads["A1001"] = 90
        summary["A1"] = "=SUM(Loads!A:A)"
    elif case == "table":
        loads["CA1"], loads["CA2"] = "Factor", 2
        loads.add_table(Table(displayName="Factors", ref="CA1:CA2"))
        summary["A1"] = "=SUM(Factors[Factor])"
    else:
        loads.merge_cells("D1:E1")
        loads["D1"] = "PASS"
        if case == "array":
            summary["A1"] = ArrayFormula("A1", '=COUNTIF(Loads!D1:E1,"PASS")')
        else:
            scope = book if case == "workbook name" else summary
            scope.defined_names.add(DefinedName("StatusCell", attr_text="'Loads'!$D$1"))
            summary["A1"] = '=IF(StatusCell="PASS","PASS","CHECK")'

    report = tmp_path / "report.xlsx"
    template = report if parallel else tmp_path / "template.xlsx"
    _workbook(report, previous=[[123]])
    book.save(template)
    before = report.read_bytes()
    (tmp_path / "new.csv").write_text("kN\n10\n")
    csv = _group("new", report.name, "Loads")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        outcome, = result["processing_results"]
        assert not outcome["success"]
        assert address in outcome["message"]
    else:
        group = {"target": {"template": template, "filename": report.name}, "csvs": [csv]}
        with pytest.raises(ValueError, match=address):
            ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    assert report.read_bytes() == before


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("case", [
    "span", "table column", "offset", "range offset", "indirect", "range index", "csv", "header",
])
def test_ambiguous_factor_preserves_report(tmp_path, parallel, case):
    book = openpyxl.Workbook()
    loads = book.active
    loads.title = "Loads"
    loads["A2"], loads["CA1"], loads["CA2"] = 90, "Factor", 2
    book.create_sheet("Extras")
    summary = book.create_sheet("Summary")
    reading = "Loads!CB2"
    content = "kN\n10\n"
    if case == "span":
        reading = "SUM(Loads:Extras!CA2)*Loads!A2"
    elif case == "table column":
        loads["CB1"], loads["CB2"] = "Adjusted", "=[@Factor]*A2"
        loads.add_table(Table(displayName="Factors", ref="CA1:CB2"))
    elif case == "offset":
        loads["CB2"] = "=OFFSET(CA1,1,0)*A2"
    elif case == "range offset":
        loads["CB2"] = "=SUM(CA1:OFFSET(CA1,1,0))*A2"
    elif case == "range index":
        loads["CB2"] = "=SUM(CA2:INDEX(CA3:CA10,1))*A2"
    elif case == "indirect":
        loads["CB2"] = '=INDIRECT("CA2")*A2'
    else:
        reading = "Loads!A2" if case == "csv" else "Loads!A1"
        content = "kN\n=CA2*10\n" if case == "csv" else "=CA2*10\n10\n"
    summary["A1"] = f'=IF({reading}>15,"FAIL","PASS")'
    report = tmp_path / "report.xlsx"
    template = report if parallel else tmp_path / "template.xlsx"
    _workbook(report, previous=[[123]])
    book.save(template)
    before = report.read_bytes()
    (tmp_path / "new.csv").write_text(content)
    csv = _group("new", report.name, "Loads")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        outcome, = result["processing_results"]
        assert not outcome["success"]
        assert "formula" in outcome["message"].lower()
    else:
        group = {"target": {"template": template, "filename": report.name}, "csvs": [csv]}
        with pytest.raises(ValueError, match="(?i)formula"):
            ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    assert report.read_bytes() == before


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("dependency", ["conditional formatting", "chart", "chartsheet"])
def test_csv_refuses_to_discard_warning_inputs(tmp_path, parallel, dependency):
    book = openpyxl.Workbook()
    loads = book.active
    loads.title = "Loads"
    loads["A2"] = 90
    if dependency == "conditional formatting":
        loads["CA1"], loads["CA2"] = "Load factor", 2
        red = PatternFill("solid", fgColor="FF0000")
        loads.conditional_formatting.add("A2", FormulaRule(formula=["$CA$2*A2>15"], fill=red))
    else:
        loads["CA1"] = "Allowable load (kN)"
        loads["CA2"] = loads["CA3"] = 15
        chart = LineChart()
        chart.add_data(Reference(loads, min_col=loads["CA2"].column, min_row=2, max_row=3))
        summary = (book.create_sheet if dependency == "chart" else book.create_chartsheet)("Summary")
        summary.add_chart(chart)

    report = tmp_path / "report.xlsx"
    template = report if parallel else tmp_path / "template.xlsx"
    _workbook(report, previous=[[123]])
    book.save(template)
    before = report.read_bytes()
    (tmp_path / "new.csv").write_text("kN\n10\n")
    csv = _group("new", report.name, "Loads")
    if parallel:
        result = ExcelUtilitiesParallel().csv_copy_to_excel_parallel(_cfg(tmp_path, [csv]))
        outcome, = result["processing_results"]
        assert not outcome["success"]
        assert dependency in outcome["message"]
    else:
        group = {"target": {"template": template, "filename": report.name}, "csvs": [csv]}
        with pytest.raises(ValueError, match=dependency):
            ExcelUtilities().csv_copy_to_excel(_cfg(tmp_path, [group]))
    assert report.read_bytes() == before


def test_csv_replaces_referenced_reading_inside_the_new_data(tmp_path):
    template = tmp_path / "template.xlsx"
    report = tmp_path / "report.xlsx"
    book = openpyxl.Workbook()
    book.active.title = "Loads"
    book.active["A1001"] = 90
    book.create_sheet("Summary")["A1"] = "=SUM(Loads!A:A)"
    book.save(template)
    csv = tmp_path / "new.csv"
    csv.write_text("kN\n" + "0\n" * 999 + "10\n")
    import_csv_sheets(report, template, [(csv, "Loads")])
    output = openpyxl.load_workbook(report)
    assert output["Loads"]["A1001"].value == 10
    assert output["Summary"]["A1"].value == "=SUM(Loads!A:A)"


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("kind", ["array", "name", "LET"])
def test_csv_keeps_unrelated_formula_and_title(tmp_path, parallel, kind):
    path = tmp_path / "report.xlsx"
    book = openpyxl.Workbook()
    loads = book.active
    loads.title = "Loads"
    loads.merge_cells("CA1:CC1")
    loads["CA1"] = "Heading"
    loads["A2"] = 90
    if kind == "array":
        book.create_sheet("Summary")["A1"] = ArrayFormula("A1", "=MAX(Loads!A2:A10*2)")
    elif kind == "name":
        book.defined_names.add(DefinedName("SafetyFactor", attr_text="2"))
        loads["CA5"] = "=SafetyFactor*A2"
    else:
        loads["CA5"] = "=LET(reading,A2,reading*2)"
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
    assert output["Loads"]["A2"].value == 10
    assert output["Loads"]["CA1"].value == "Heading"
    if kind == "array":
        assert output["Summary"]["A1"].value.text == "=MAX(Loads!A2:A10*2)"
    else:
        assert output["Loads"]["CA5"].value == loads["CA5"].value


@pytest.mark.parametrize("invalid", [
    True, np.bool_(False), np.ma.masked, np.nan, None, 1j, datetime.timedelta(days=1),
    datetime.datetime(2026, 1, 1), np.timedelta64(1, "ns"), np.datetime64("2026-01-01"), " ",
])
def test_csv_import_refuses_invalid_arguments_before_writing(tmp_path, monkeypatch, invalid):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="worksheet"):
        list(_formula_ranges(invalid))
    with pytest.raises(ValueError), _staged_output(invalid):
        pytest.fail("invalid output path was accepted")
    report = tmp_path / "report.xlsx"
    _workbook(report, Loads=[[99]])
    before = report.read_bytes()
    csv = tmp_path / "new.csv"
    csv.write_text("kN\n10\n")
    for args in [
        (invalid, report, [(csv, "Loads")]),
        (report, invalid, [(csv, "Loads")]),
        (report, report, invalid),
        (report, report, [(invalid, "Loads")]),
        (report, report, [(csv, invalid)]),
    ]:
        with pytest.raises(ValueError):
            import_csv_sheets(*args)
        assert report.read_bytes() == before
