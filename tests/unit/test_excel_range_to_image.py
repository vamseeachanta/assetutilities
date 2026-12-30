# ABOUTME: Tests for exporting Excel ranges as pictures without Microsoft Excel.
# ABOUTME: Reads the text and colours handed to the table, so the expected values are exact.

import datetime
import json

import numpy as np

import matplotlib

matplotlib.use("Agg")

import matplotlib.axes
import openpyxl
import pytest
from assetutilities.modules.excel_utilities import (
    ExcelUtilitiesParallel,
    excel_utilities,
)
from assetutilities.modules.excel_utilities.excel_utilities import ExcelUtilities
from openpyxl.styles import Font, PatternFill
from openpyxl.styles.numbers import BUILTIN_FORMATS


@pytest.fixture
def tables(monkeypatch):
    """Collect every table drawn, with its text and the finished table object."""
    drawn = []
    real_table = matplotlib.axes.Axes.table

    def record(self, *args, **kwargs):
        table = real_table(self, *args, **kwargs)
        drawn.append((kwargs["cellText"], table, kwargs["colWidths"]))
        return table

    monkeypatch.setattr(matplotlib.axes.Axes, "table", record)
    return drawn


def _export(folder, book, cell_range, sheets=("data",), **options):
    book.save(folder / "book.xlsx")
    cfg = {
        "task": "excel_to_image",
        "use_matplotlib_fallback": True,
        "files": [
            {
                "io": "book.xlsx",
                "sheet_name": list(sheets),
                "range": [cell_range],
                "output_extension": ["png"],
                "output_dir": None,
            }
        ],
        "Analysis": {
            "analysis_root_folder": str(folder),
            "result_folder": str(folder),
        },
    }
    cfg.update(options)
    ExcelUtilities().excel_utility_router(cfg)


def _book(name="data"):
    book = openpyxl.Workbook()
    book.active.title = name
    return book, book.active


def test_values_follow_the_cell_number_format(tmp_path, tables):
    book, sheet = _book()
    cells = [
        (0.256, "0.0%", "25.6%"),
        (0.15, "0%", "15%"),
        (0.95, "0.00", "0.95"),
        (3.14159, "0.00", "3.14"),
        (41.9, "0", "42"),
        (2.5, "General", "2.50"),
        ("text", "General", "text"),
        (None, "General", ""),
        (True, "General", "TRUE"),
    ]
    for row, (value, number_format, _) in enumerate(cells, start=1):
        sheet.cell(row, 1, value).number_format = number_format
    _export(tmp_path, book, ["A1", "A9"])
    (text, _, _), = tables
    assert [row[0] for row in text] == [expected for _, _, expected in cells]
    assert (tmp_path / "book_data_A1A9.png").stat().st_size > 0


def test_references_are_followed_to_other_cells_and_sheets(tmp_path, tables):
    book, sheet = _book()
    inputs = book.create_sheet("inputs")
    inputs["A1"], inputs["B1"], inputs["C1"] = 7, "=inputs!A1", "run_hwl_l095"
    sheet["A1"] = "=inputs!A1"
    sheet["A2"] = "=inputs!B1"  # a reference to a reference
    sheet["A3"] = "=$B$3"
    sheet["B3"] = 12
    sheet["A4"] = "=SUM(B1:B3)"  # not evaluated: shown empty, not as a wrong number
    sheet["A5"] = "=inputs!Z9"
    sheet["A6"] = "=absent!A1"
    _export(tmp_path, book, ["A1", "A6"])
    (text, _, _), = tables
    assert [row[0] for row in text] == ["7.00", "7.00", "12.00", "", "", ""]


def test_merged_cells_show_their_value_once(tmp_path, tables):
    book, sheet = _book()
    sheet["A1"] = "title"
    sheet.merge_cells("A1:B2")
    sheet["C2"] = "x"
    _export(tmp_path, book, ["A1", "C2"])
    (text, _, _), = tables
    assert text == [["title", "", ""], ["", "", "x"]]


def test_colours_bold_and_column_widths_are_kept(tmp_path, tables):
    book, sheet = _book()
    sheet["A1"], sheet["B1"], sheet["A2"] = "a", "b", "header"
    sheet["A1"].fill = PatternFill("solid", fgColor="FF00FF00")
    sheet["A1"].font = Font(bold=True, color="FFFF0000")
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 10
    sheet.row_dimensions[1].height = 40
    _export(tmp_path, book, ["A1", "B2"])
    (_, table, widths), = tables
    to_hex = matplotlib.colors.to_hex
    assert to_hex(table[0, 0].get_facecolor()) == "#00ff00"
    assert to_hex(table[0, 0].get_text().get_color()) == "#ff0000"
    assert table[0, 0].get_text().get_weight() == "bold"
    assert to_hex(table[0, 1].get_facecolor()) == "#ffffff"
    assert to_hex(table[0, 1].get_text().get_color()) == "#000000"
    # The second and third rows are drawn as header rows.
    assert to_hex(table[1, 0].get_facecolor()) == "#ffcc99"
    assert widths == [0.75, 0.25]


def test_missing_sheets_and_files_are_skipped(tmp_path, tables):
    book, sheet = _book()
    sheet["A1"] = 1
    _export(tmp_path, book, ["A1", "A1"], sheets=("absent", "data"))
    assert len(tables) == 1
    cfg_file = {"io": "absent.xlsx"}
    ExcelUtilities().excel_to_image(
        {
            "use_matplotlib_fallback": True,
            "files": [cfg_file],
            "Analysis": {"analysis_root_folder": str(tmp_path)},
        }
    )
    assert len(tables) == 1


def test_an_unreadable_workbook_is_reported_not_raised(tmp_path, tables):
    (tmp_path / "bad.xlsx").write_text("not a workbook")
    ExcelUtilities()._export_with_openpyxl(str(tmp_path / "bad.xlsx"), {}, "bad", {})
    assert tables == []


def test_output_directory_is_used_when_it_exists(tmp_path):
    (tmp_path / "pictures").mkdir()
    book, sheet = _book()
    sheet["A1"] = 1
    book.save(tmp_path / "book.xlsx")
    file = {
        "sheet_name": ["data"],
        "range": [["A1", "A1"]],
        "output_extension": ["png"],
        "output_dir": str(tmp_path / "pictures"),
    }
    ExcelUtilities()._export_with_openpyxl(
        str(tmp_path / "book.xlsx"), file, "book", {}
    )
    assert [p.name for p in (tmp_path / "pictures").iterdir()] == ["book_data_A1A1.png"]


def test_excel_is_required_unless_the_fallback_is_chosen(monkeypatch):
    monkeypatch.setattr(excel_utilities, "XLWINGS_AVAILABLE", False)
    with pytest.raises(ImportError, match="xlwings is required"):
        ExcelUtilities().excel_to_image({"files": []})


@pytest.mark.parametrize("excel_only", [True, False])
def test_missing_excel_falls_back_unless_excel_is_forced(monkeypatch, excel_only):
    class NoExcel:
        @staticmethod
        def App(**_kwargs):
            raise OSError("no Excel here")

    monkeypatch.setattr(excel_utilities, "XLWINGS_AVAILABLE", True)
    monkeypatch.setattr(excel_utilities, "xw", NoExcel, raising=False)
    cfg = {"files": [], "force_excel_only": excel_only}
    if excel_only:
        with pytest.raises(RuntimeError, match="Excel is required"):
            ExcelUtilities().excel_to_image(cfg)
    else:
        ExcelUtilities().excel_to_image(cfg)


@pytest.mark.parametrize(
    ("name", "pattern", "result"),
    [
        ("case_l015_x", "l015", 0.15),
        ("case_l095_x", "l095", 0.95),
        ("125km3_a", "125km3", "125K m3"),
        ("180km3_a", "180km3", "180K m3"),
        ("a_pb", "_pb", "Port"),
        ("a_sb", "_sb", "SB"),
        ("a_HWL", "hwl", "HHWL"),
        ("a_lwl", "lwl", "LLWL"),
        ("a_cl_b", "_cl_", "Colinear"),
        ("a_ncl_b", "_ncl_", "Non-colinear"),
    ],
)
def test_search_formulas_read_the_label_from_the_inputs_sheet(name, pattern, result):
    book, _ = _book("inputs")
    book["inputs"]["A3"] = name
    formula = f'=IF(ISNUMBER(SEARCH("{pattern}",inputs!A3)),{json.dumps(result)},"")'
    assert ExcelUtilities()._evaluate_simple_formula(formula, book) == result


def test_search_displays_the_selected_factor(tmp_path, tables):
    book, sheet = _book()
    inputs = book.create_sheet("inputs")
    inputs["A1"], inputs["A2"] = "case_l015", "other"
    for row in (1, 2):
        cell = sheet[f"A{row}"]
        cell.value = f'=IF(ISNUMBER(SEARCH("l015",inputs!A{row})),0.85,0.5)'
        cell.number_format = "0%"
    _export(tmp_path, book, ["A1", "A2"])
    assert tables[0][0] == [["85%"], ["50%"]]


def test_nested_search_displays_first_matching_literal(tmp_path, tables):
    book, sheet = _book()
    inputs = book.create_sheet("inputs")
    for row, label in enumerate(["l015_l095", "case_L095", "other"], start=1):
        inputs[f"A{row}"] = label
        sheet[f"A{row}"] = (
            f'=IF(ISNUMBER(SEARCH("l015",inputs!A{row})),0.15,'
            f'IF(ISNUMBER(SEARCH("l095",inputs!A{row})),0.95,""))'
        )
    _export(tmp_path, book, ["A1", "A3"])
    assert tables[0][0] == [["0.15"], ["0.95"], [""]]


@pytest.mark.parametrize(
    "value,code,expected",
    [
        (15, '0"%"', "15%"),
        (15, r"0\%", "15%"),
        (0.0032, "0.0000", "0.0032"),
        (-0.9, "0", "-1"),
        (-0.5, "0", "-1"),
        (False, "General", "FALSE"),
        (0.49, "#.00", ".49"),
        (0.85, "#.00", ".85"),
        (1234.5, "#,##0.00", "1,234.50"),
        (1234.56, "[$$-409]#,##0.00", "1,234.56"),
        (0.45, "[$$-409]#,##0.00", "0.45"),
        (12.34, "00.00", "12.34"),
        (12.34, "#.00", "12.34"),
        (12.34, "#.0", "12.3"),
        (0.125, "#%", "13%"),
        (0.125, "0.0%", "12.5%"),
        (2.5, "0.##", "2.5"),
        (2.0, "0.##", "2."),
        (np.int32(7), "0.0", "7.0"),
        (1.25, "# ?/?", "1 1/4"),
        (5.25, "# ???/???", "5 1/4"),
        (0.375, "# ?/?", "3/8"),
        (-0.375, "# ??/??", "-3/8"),
        (0.0125, "# ?/?", "0.0125"),  # 1/80 needs two denominator digits
        (0.04, "0.0E+00", "4.0E-02"),
        (np.int32(12200000), "0.00E+00", "1.22E+07"),
        (-0.004, "0.0e-00", "-4.0e-03"),
        (0, "0.0E+00", "0.0E+00"),
        (0.004, "0.0E00", "0.004"),
        (0.004, "##0.0E+0", "0.004"),  # unsupported engineering notation
        (float("nan"), "0.00", ""),
    ],
)
def test_image_preserves_readings(tmp_path, tables, value, code, expected):
    book, sheet = _book()
    sheet["A1"] = value
    sheet["A1"].number_format = code
    _export(tmp_path, book, ["A1", "A1"])
    assert tables[0][0] == [[expected]]


@pytest.mark.parametrize("utility", [ExcelUtilities, ExcelUtilitiesParallel])
@pytest.mark.parametrize(
    "name,source,target,value",
    [
        ("Loads", "B2", "A3", 42),
        ("Loads", "B2", "C4", 42),
        ("EditingTable", None, None, 125),
    ],
)
def test_closed_workbook_reference(tmp_path, utility, name, source, target, value):
    book, sheet = _book(name)
    sheet[source or "BH5"] = value
    book.save(tmp_path / "loads.xlsx")
    cfg = {
        "task": "cross_reference_values_from_closed_workbooks",
        "files": {
            "source": {
                "path": str(tmp_path),
                "workbook": "loads.xlsx",
                "worksheet": name,
                "cell_range": source,
            },
            "target": {
                "path": f"{tmp_path}/",
                "workbook": "refs.xlsx",
                "worksheet": "Summary",
                "cell_range": target,
            },
        },
    }
    for router in ("router", "excel_utility_router"):
        getattr(utility(), router)(cfg)
        result = openpyxl.load_workbook(tmp_path / "refs.xlsx", data_only=True)
        assert result["Summary"][target or "A3"].value == value
        assert result["Summary"]["A2"].value is None


@pytest.mark.parametrize(
    "value,pattern,expected",
    [
        (datetime.datetime(2026, 1, 1), "2026", 0.5),  # serial 46023
        (datetime.datetime(2026, 1, 1), "46023", 0.85),
        (datetime.time(12, 0), ":", 0.5),  # serial 0.5
        (datetime.time(12, 0), "0.5", 0.85),
        (True, "TRU", 0.85),
        (np.int32(125), "12", 0.85),
        (1 / 3, "3", None),  # General text would round: not guessed
    ],
)
def test_search_sees_the_text_excel_sees(value, pattern, expected):
    book, _ = _book("inputs")
    book["inputs"]["A1"] = value
    formula = f'=IF(ISNUMBER(SEARCH("{pattern}",inputs!A1)),0.85,0.5)'
    assert ExcelUtilities()._evaluate_simple_formula(formula, book) == expected


def _reference(tmp_path, source_sheet="Loads", target_sheet="Summary"):
    return {
        "task": "cross_reference_values_from_closed_workbooks",
        "files": {
            "source": {"path": str(tmp_path), "workbook": "loads.xlsx",
                       "worksheet": source_sheet, "cell_range": "B2"},
            "target": {"path": f"{tmp_path}/", "workbook": "refs.xlsx",
                       "worksheet": target_sheet, "cell_range": "A3"},
        },
    }


@pytest.mark.parametrize("utility", [ExcelUtilities, ExcelUtilitiesParallel])
@pytest.mark.parametrize("error", ["#N/A", "#DIV/0!"])
def test_reference_keeps_an_excel_error(tmp_path, utility, error):
    book, sheet = _book("Loads")
    sheet["B2"] = error
    assert sheet["B2"].data_type == "e"
    book.save(tmp_path / "loads.xlsx")
    utility().router(_reference(tmp_path))
    cell = openpyxl.load_workbook(tmp_path / "refs.xlsx")["Summary"]["A3"]
    assert (cell.value, cell.data_type) == (error, "e")


@pytest.mark.parametrize("utility", [ExcelUtilities, ExcelUtilitiesParallel])
@pytest.mark.parametrize("formula", ["=40+2", "=B1+2"])
def test_uncached_formula_preserves_the_target(tmp_path, utility, formula):
    book, sheet = _book("Loads")
    sheet["B1"] = 40
    sheet["B2"] = formula  # openpyxl saves no calculated result
    book.save(tmp_path / "loads.xlsx")
    target, summary = _book("Summary")
    summary["A3"] = 99
    target.save(tmp_path / "refs.xlsx")
    before = (tmp_path / "refs.xlsx").read_bytes()
    with pytest.raises(ValueError, match="without a saved result"):
        utility().router(_reference(tmp_path))
    assert (tmp_path / "refs.xlsx").read_bytes() == before


@pytest.mark.parametrize("utility", [ExcelUtilities, ExcelUtilitiesParallel])
def test_reference_updates_the_sheet_named_in_other_case(tmp_path, utility):
    book, sheet = _book("Loads")
    sheet["B2"] = 42
    book.save(tmp_path / "loads.xlsx")
    target, report = _book("Report")
    report["A3"] = 99
    target.save(tmp_path / "refs.xlsx")
    utility().router(_reference(tmp_path, "loads", "report"))
    result = openpyxl.load_workbook(tmp_path / "refs.xlsx")
    assert result.sheetnames == ["Report"]
    assert result["Report"]["A3"].value == 42


@pytest.mark.parametrize(
    "invalid",
    [
        True, np.bool_(False), np.ma.masked, float("nan"), None, 1j,
        datetime.timedelta(days=1), datetime.datetime(2026, 1, 1),
        np.timedelta64(1, "ns"), np.datetime64("2026-01-01"), "bad",
    ],
)
def test_numeric_formatting_rejects_invalid_inputs(invalid):
    with pytest.raises(ValueError):
        excel_utilities._display_value(invalid, "0.0E+00")
    with pytest.raises(ValueError):
        excel_utilities._display_value(np.int32(10), invalid)


def test_invalid_format_text_is_refused():
    with pytest.raises(ValueError, match="number format"):
        excel_utilities._display_value(np.int32(7), "not a format")


def test_serial_dates_and_times_refresh_the_entire_image(tmp_path, tables):
    book, sheet = _book()
    inputs = book.create_sheet("inputs")
    inputs["A1"] = datetime.time(12)
    inputs["A2"] = datetime.date(2026, 1, 1)
    sheet["A1"] = 100
    for row, code in enumerate(["h:mm", "[h]:mm:ss", "d-mmm-yy", "mm:ss.00"], 2):
        cell = sheet.cell(row, 1, "=inputs!A2" if row == 4 else "=inputs!A1")
        cell.number_format = code
    _export(tmp_path, book, ["A1", "A5"])
    png = tmp_path / "book_data_A1A5.png"
    before = png.read_bytes()
    sheet["A1"] = 250
    inputs["A1"] = 12 / 24
    inputs["A1"].number_format = "General"
    inputs["A2"] = (inputs["A2"].value - datetime.date(1899, 12, 30)).days
    inputs["A2"].number_format = "General"
    _export(tmp_path, book, ["A1", "A5"])
    assert len(tables) == 2
    assert tables[0][0][1] == ["12:00:00"]
    assert tables[1][0] == [["250.00"], ["0.5"], ["0.5"], ["46023"], ["0.5"]]
    assert png.read_bytes() != before


@pytest.mark.parametrize("code", ["d-mmm-yy", "yy/mm/dd@", "h:mm:ss@"])
def test_search_date_serial_refreshes_png_with_other_readings(tmp_path, tables, code):
    book, sheet = _book()
    inputs = book.create_sheet("inputs")
    inputs["A1"] = "x"
    sheet["A1"] = '=IF(ISNUMBER(SEARCH("x",inputs!A1)),46023,46024)'
    sheet["A1"].number_format = code
    sheet["A2"] = np.int32(7)
    _export(tmp_path, book, ["A1", "A2"])
    png = tmp_path / "book_data_A1A2.png"
    before = png.read_bytes()
    inputs["A1"] = "y"
    _export(tmp_path, book, ["A1", "A2"])
    assert [table[0] for table in tables] == [
        [["46023.0"], ["7.00"]],
        [["46024.0"], ["7.00"]],
    ]
    assert png.read_bytes() != before


@pytest.mark.parametrize("code", ["yyyy-mm-dd (ddd)", "dd-mmm-yyyy (ddd)", "h:mm (AM/PM)"])
def test_parenthesized_date_refreshes_png(tmp_path, tables, code):
    book, sheet = _book()
    days = (datetime.date(2026, 1, 1) - datetime.date(1899, 12, 30)).days
    book.create_sheet("inputs")["A1"] = np.int32(days)
    sheet["A1"], sheet["B1"] = "=inputs!A1", 100
    _export(tmp_path, book, ["A1", "B1"])
    png = tmp_path / "book_data_A1B1.png"
    before = png.read_bytes()
    sheet["A1"].number_format = code
    sheet["B1"] = np.int32(250)
    _export(tmp_path, book, ["A1", "B1"])
    assert tables[-1][0] == [["46023", "250.00"]]
    assert png.read_bytes() != before


def test_failed_image_export_raises_with_previous_png_intact(tmp_path):
    book, sheet = _book()
    sheet["A1"] = 100
    _export(tmp_path, book, ["A1", "A1"])
    png = tmp_path / "book_data_A1A1.png"
    before = png.read_bytes()
    sheet["A1"] = 250
    sheet["A1"].number_format = "[>=oops]0"
    with pytest.raises(ValueError, match="number format"):
        _export(tmp_path, book, ["A1", "A1"])
    assert png.read_bytes() == before


@pytest.mark.parametrize("format_id", [41, 42, 43])
def test_accounting_zero_refreshes_the_entire_image(tmp_path, tables, format_id):
    book, sheet = _book()
    for row, value in enumerate([1250, 300], 1):
        sheet.cell(row, 1, value).number_format = BUILTIN_FORMATS[format_id]
    _export(tmp_path, book, ["A1", "A2"])
    png = tmp_path / "book_data_A1A2.png"
    before = png.read_bytes()
    suffix = ".00" if format_id == 43 else ""
    assert tables[0][0] == [["1,250" + suffix], ["300" + suffix]]
    sheet["A2"] = np.int32(0)
    _export(tmp_path, book, ["A1", "A2"])
    assert len(tables) == 2
    assert tables[1][0] == [["1,250" + suffix], ["0"]]
    assert png.read_bytes() != before


def test_numeric_zero_is_visible_for_a_literal_dash_section():
    assert excel_utilities._display_value(np.int32(0), "0;0;-") == "0"


def test_malformed_inactive_format_is_refused():
    with pytest.raises(ValueError, match="number format"):
        excel_utilities._display_value(np.int32(0), "0;bad;0")


def test_image_selects_numeric_section_before_rounding(tmp_path, tables):
    book, sheet = _book()
    for row, (value, code) in enumerate([
        (-0.49, "0;[Red]-0.00"),
        (-0.004, "0%;[Red]-0.0%"),
        (-0.49, '0";";-0.00'),
        (-0.49, r"0\;;-0.00"),
        (-0.004, "0;[Red]-0.0%"),
        (np.int32(0), "0;[Red]-0.00;0.000;@"),
        (np.int32(7), "0;[Red]-0.00;0.000;@"),
    ], 1):
        sheet.cell(row, 1, value).number_format = code
    _export(tmp_path, book, ["A1", "A7"])
    assert tables[0][0] == [
        ["-0.49"], ["-0.4%"], ["-0.49"], ["-0.49"], ["-0.4%"], ["0.000"], ["7"]
    ]


def test_general_preserves_small_search_literals_and_readings(tmp_path, tables):
    book, sheet = _book()
    inputs = book.create_sheet("inputs")
    for row, label in enumerate(["x", "y"], 1):
        inputs[f"A{row}"] = label
        sheet[f"A{row}"] = f'=IF(ISNUMBER(SEARCH("x",inputs!A{row})),0.0032,-0.00001)'
    sheet["A3"] = 1.23456
    sheet["A4"] = 0.0032
    sheet["A4"].number_format = "0.00"
    _export(tmp_path, book, ["A1", "A4"])
    assert tables[0][0] == [["0.0032"], ["-0.00001"], ["1.23456"], ["0.00"]]


@pytest.mark.parametrize("code", ["0;0;0;@;0", '0;"unclosed', "0;malformed", "bad0"])
def test_malformed_number_sections_are_refused(code):
    with pytest.raises(ValueError, match="number format"):
        excel_utilities._display_value(np.int32(-7), code)


@pytest.mark.parametrize("code", ["[>=1]0;[<1]0.00", "[Red][>=1]0;[Blue][<1]0.00"])
def test_conditional_format_selects_before_rounding(tmp_path, tables, code):
    book, sheet = _book()
    for row, value in enumerate([0.49, np.int32(1), 1.01, 0, -0.49], 1):
        sheet.cell(row, 1, value).number_format = code
    _export(tmp_path, book, ["A1", "A5"])
    assert tables[0][0] == [["0.49"], ["1"], ["1"], ["0.00"], ["-0.49"]]


@pytest.mark.parametrize("code,expected", [
    ("[>1]0;0.00", "0.49"),
    ("[=0]0;[<>0]0.0%", "49.0%"),
    ("[>1]0;[<=0]0;0.000", "0.490"),
    ("[>1]0;[<0]0", "0.49"),
    ("[>1]0;[<0]0;[=0]0", "0.49"),
])
def test_conditional_fallback_preserves_reading(code, expected):
    assert excel_utilities._display_value(0.49, code) == expected


@pytest.mark.parametrize("code", ["[>=bad]0", "[><1]0", "[=NaN]0", "[>=]0"])
def test_malformed_condition_is_refused(code):
    with pytest.raises(ValueError, match="number format"):
        excel_utilities._display_value(np.int32(7), code)


@pytest.mark.parametrize("invalid", [
    True, np.bool_(False), np.ma.masked, np.nan, None, 1j, datetime.timedelta(days=1),
    datetime.datetime(2026, 1, 1), np.timedelta64(1, "ns"), np.datetime64("2026-01-01"), " ",
])
def test_image_export_rejects_invalid_arguments(tmp_path, invalid):
    path = tmp_path / "book.xlsx"
    openpyxl.Workbook().save(path)
    for index in range(4):
        args = [path, {}, "book", {}]
        args[index] = invalid
        with pytest.raises(ValueError):
            ExcelUtilities()._export_with_openpyxl(*args)


def test_image_write_error_propagates_without_publishing_partial_png(tmp_path, monkeypatch):
    book, sheet = _book()
    sheet["A1"] = 100
    png = tmp_path / "book_data_A1A1.png"
    png.write_bytes(b"previous image")

    def fail_write(path, **kwargs):
        with open(path, "wb") as stream:
            stream.write(b"partial")
        raise OSError("write failed")

    monkeypatch.setattr(excel_utilities.plt, "savefig", fail_write)
    with pytest.raises(OSError, match="write failed"):
        _export(tmp_path, book, ["A1", "A1"])
    assert png.read_bytes() == b"previous image"


@pytest.mark.parametrize("invalid", [
    True, np.bool_(False), np.ma.masked, np.nan, None, 1j, datetime.timedelta(days=1),
    datetime.datetime(2026, 1, 1), np.timedelta64(1, "ns"), np.datetime64("2026-01-01"), " ",
])
def test_render_rejects_invalid_arguments(tmp_path, monkeypatch, invalid):
    monkeypatch.chdir(tmp_path)
    book, sheet = _book()
    for index in range(7):
        args = [sheet, sheet, book, book, "A1", "A1", tmp_path / "out.png"]
        args[index] = invalid
        with pytest.raises(ValueError):
            ExcelUtilities()._export_range_as_image_openpyxl(*args)
    assert not (tmp_path / "out.png").exists()


def test_malformed_date_text_is_refused():
    with pytest.raises(ValueError, match="number format"):
        excel_utilities._display_value(np.int32(7), "hey")
