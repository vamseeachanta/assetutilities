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
from assetutilities.engine import engine
from assetutilities.modules.excel_utilities import (
    ExcelUtilities,
    ExcelUtilitiesParallel,
)
from assetutilities.modules.excel_utilities import excel_utilities_parallel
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


def test_sequential_copy_skips_a_workbook_with_a_missing_csv(tmp_path):
    # The workbook is removed at the missing file; the next file used to fail on it.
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
    ExcelUtilities().excel_utility_router(cfg)
    assert not (tmp_path / "bad.xlsx").exists()
    assert _rows(tmp_path / "good.xlsx", "data") == new


@pytest.mark.parametrize("enabled", [True, False])
def test_groups_that_share_a_workbook_all_arrive(tmp_path, monkeypatch, enabled):
    # Each thread saves the whole workbook, so without an order the last one wins.
    real_load = excel_utilities_parallel.load_workbook

    def slow_load(*args, **kwargs):
        book = real_load(*args, **kwargs)
        time.sleep(0.05)
        return book

    monkeypatch.setattr(excel_utilities_parallel, "load_workbook", slow_load)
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
    # A workbook that could not be updated is removed, not left with old values.
    assert not (tmp_path / "stale.xlsx").exists()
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


def _embedded(root, target):
    """One embedded group whose CSV is missing, so the copy is removed again."""
    cfg = _cfg(root, [])
    cfg["Analysis"]["embed"] = True
    cfg["data"]["groups"] = [
        {
            "target": {"template": "template.xlsx", "filename": target},
            "csvs": [
                {"input": {"filename": "absent.csv"}, "target": {"sheet_name": "d"}}
            ],
        }
    ]
    return cfg


@pytest.fixture
def embedded_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    _workbook(root / "template.xlsx", data=[["template"]])
    outside = tmp_path / "outside.xlsx"
    outside.write_bytes(b"external workbook")
    return root, outside


@pytest.mark.parametrize("name", ["results", "results/", "", ".", "results/.."])
def test_embedded_target_folder_is_refused(embedded_root, name):
    # Copying into a folder writes <folder>/template.xlsx, here a link to outside.
    root, outside = embedded_root
    (root / "results").mkdir()
    (root / "results" / "template.xlsx").symlink_to(outside)
    with pytest.raises(ValueError):
        ExcelUtilities().csv_copy_to_excel(_embedded(root, name))
    assert outside.read_bytes() == b"external workbook"
    assert (root / "results" / "template.xlsx").is_symlink()


def test_embedded_target_link_outside_the_root_is_not_deleted(embedded_root, tmp_path):
    # The link points inside the root, but the entry os.remove deletes is outside.
    root, _ = embedded_root
    inside = root / "inside.xlsx"
    _workbook(inside, data=[["inside"]])
    link = tmp_path / "link.xlsx"
    link.symlink_to(inside)
    with pytest.raises(ValueError, match="outside"):
        ExcelUtilities().csv_copy_to_excel(_embedded(root, str(link)))
    assert link.is_symlink()
    assert _rows(inside, "data") == [["inside"]]


def test_embedded_target_hard_link_preserves_both_names(embedded_root):
    root, outside = embedded_root
    target = root / "hard.xlsx"
    target.hardlink_to(outside)
    with pytest.raises(ValueError, match="hard link"):
        ExcelUtilities().csv_copy_to_excel(_embedded(root, target.name))
    assert outside.read_bytes() == b"external workbook"
    assert target.samefile(outside)


def test_embedded_final_dot_refused_before_creating_folder(embedded_root):
    root, _ = embedded_root
    cfg = _embedded(root, "fresh/.")
    cfg["data"]["groups"][0]["csvs"] = []
    with pytest.raises(ValueError, match="file name"):
        ExcelUtilities().csv_copy_to_excel(cfg)
    assert not (root / "fresh").exists()


def test_embedded_target_link_inside_the_root_still_works(embedded_root):
    root, _ = embedded_root
    _csv(root, "new", [1])
    (root / "real.xlsx").write_bytes(b"")
    (root / "alias.xlsx").symlink_to(root / "real.xlsx")
    cfg = _embedded(root, "alias.xlsx")
    cfg["data"]["groups"][0]["csvs"][0]["input"]["filename"] = "new.csv"
    ExcelUtilities().csv_copy_to_excel(cfg)
    assert _rows(root / "real.xlsx", "d") == [["name", "value"], ["new", 1]]


@pytest.mark.parametrize(
    "name",
    [
        None,
        float("nan"),
        True,
        np.bool_(True),
        np.int32(3),
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-30"),
        datetime.date(2026, 12, 30),
        datetime.timedelta(days=1),
        1 + 2j,
        np.ma.masked,
        "   ",
        "a\x00b.xlsx",
    ],
)
def test_embedded_target_must_be_a_file_name(embedded_root, name):
    root, _ = embedded_root
    before = sorted(p.name for p in root.iterdir())
    with pytest.raises(ValueError, match="must be a file name"):
        ExcelUtilities().csv_copy_to_excel(_embedded(root, name))
    assert sorted(p.name for p in root.iterdir()) == before
