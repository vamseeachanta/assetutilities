# ABOUTME: Regression and branch tests for the common readers and small value helpers.
# ABOUTME: Covers ReadData, ReadFromCSV, ReadFromExcel, FromString, NumberFormat, dates and file copies.

import datetime
import sys
import types

import numpy as np
import pandas as pd
import pytest
from assetutilities.common.file_edit_split import FileSplit
from assetutilities.common.data import (
    CopyAndPasteFiles,
    DefineData,
    FromString,
    NumberFormat,
    ReadData,
    ReadFromCSV,
    ReadFromExcel,
    TransferDataFromExcelToWord,
    transform_df_datetime_to_str,
)


@pytest.fixture
def rd():
    return ReadData()


@pytest.fixture
def text_file(tmp_path):
    path = tmp_path / "t.txt"
    path.write_text("l1 1\nl2 2\nl3 3\nl4 4\n")
    return str(path)


class TestAsciiLines:
    @pytest.mark.parametrize(
        ("options", "expected"),
        [
            ({}, ["l1 1\n", "l2 2\n", "l3 3\n", "l4 4\n"]),
            ({"lines_from_end": 2}, ["l3 3\n", "l4 4\n"]),
            ({"lines_from_end": 99}, ["l1 1\n", "l2 2\n", "l3 3\n", "l4 4\n"]),
            ({"lines_from_end": 1, "start_line": 3}, ["l3 3\n", "l4 4\n"]),
            ({"start_line": [2], "end_line": [3]}, ["l2 2\n", "l3 3\n"]),
            ({"start_line": None, "end_line": None}, ["l1 1\n", "l2 2\n", "l3 3\n", "l4 4\n"]),
            ({"start_line": 4, "end_line": 99}, ["l4 4\n"]),
        ],
    )
    def test_line_selection(self, rd, text_file, options, expected):
        cfg = {"io": text_file, **options}
        assert rd.from_ascii_file_get_lines_as_string_arrays(cfg) == expected

    def test_file_name_can_be_given_in_parts(self, rd, text_file):
        cfg = {"io": [text_file[:-4], ".txt"], "end_line": 1}
        assert rd.from_ascii_file_get_lines_as_string_arrays(cfg) == ["l1 1\n"]

    def test_keyword_line_numbers_are_one_based(self, rd, text_file):
        cfg = {"io": text_file, "line": {"key_words": ["l2", "l4"]}}
        assert rd.from_ascii_file_get_line_number_containing_keywords(cfg) == [2, 4]
        cfg["line"]["transform"] = {"scale": 2, "shift": 1}
        assert rd.from_ascii_file_get_line_number_containing_keywords(cfg) == [5, 9]

    def test_single_value_is_parsed(self, rd, text_file):
        cfg = {
            "io": text_file,
            "start_line": 2,
            "end_line": 2,
            "filter": {"delimiter": " ", "column": 2, "data_type": "float"},
        }
        assert rd.from_ascii_file_get_value(cfg) == 2.0

    def test_scalar_ignores_blank_lines(self, rd, tmp_path):
        path = tmp_path / "values.txt"
        path.write_text(" \t\nb 2\n\n")
        cfg = {"io": path, "filter": {"delimiter": " ", "column": 2, "data_type": "float"}}
        assert rd.from_ascii_file_get_value(cfg) == 2.0

    def test_scalar_requires_one_record(self, rd, tmp_path):
        path = tmp_path / "values.txt"
        path.write_text("1 10\n2 20\n")
        cfg = {"io": path, "filter": {"delimiter": " ", "column": 2, "data_type": "float"}}
        with pytest.raises(ValueError, match="one record"):
            rd.from_ascii_file_get_value(cfg)

    @pytest.mark.parametrize("column", [np.int32(2), np.int64(2)])
    def test_numpy_integer_column(self, rd, text_file, column):
        cfg = {
            "io": text_file,
            "end_line": 1,
            "filter": {"delimiter": " ", "column": column, "data_type": "float"},
        }
        assert rd.from_ascii_file_get_value(cfg) == 1.0

    @pytest.mark.parametrize(
        "option",
        [
            {"text": None},
            {"delimiter": None},
            {"data_type": "floatt"},
            {"text": "l1 nan"},
        ],
    )
    def test_invalid_scalar_field(self, option):
        cfg = {"text": "l1 1", "delimiter": " ", "column": 2, "data_type": "float"}
        with pytest.raises(ValueError):
            FromString().get_value_by_delimiter({**cfg, **option})

    @pytest.mark.parametrize("column", [0, -1, True, 3, 1.5])
    def test_invalid_scalar_column(self, rd, text_file, column):
        cfg = {
            "io": text_file,
            "end_line": 1,
            "filter": {"delimiter": " ", "column": column, "data_type": "str"},
        }
        with pytest.raises(ValueError, match="column"):
            rd.from_ascii_file_get_value(cfg)

    def test_split_end_before_first_line_is_empty(self, tmp_path):
        path = tmp_path / "readings.txt"
        path.write_text("STOP\n10\n20\n30\n")
        settings = {
            "start": {"line_number": 1},
            "end": {"key_words": ["STOP"], "transform": {"scale": 1, "shift": -2}},
        }
        assert FileSplit().get_data_for_split_item(path, {}, settings) == []

    @pytest.mark.parametrize("missing", ["start", "end"])
    def test_missing_split_marker(self, text_file, missing):
        settings = {"start": {"line_number": 1}, "end": {"line_number": 4}}
        settings[missing] = {"key_words": ["absent"]}
        with pytest.raises(ValueError, match=missing):
            FileSplit().get_data_for_split_item(text_file, {}, settings)


class TestWhitespaceTable:
    def read(self, rd, tmp_path, text, **options):
        path = tmp_path / "w.txt"
        path.write_text(text)
        return rd.from_ascii_file_get_structured_data_delimited_white_space(
            {"io": str(path), **options}
        )

    def test_columns_are_returned_and_blank_lines_skipped(self, rd, tmp_path):
        assert self.read(rd, tmp_path, "1 2\n\n3 4\n\n") == [[1.0, 3.0], [2.0, 4.0]]

    def test_text_rows_are_kept_as_text(self, rd, tmp_path):
        assert self.read(rd, tmp_path, "a b\n3 4\n") == [["a", 3.0], ["b", 4.0]]

    def test_empty_selection_gives_no_columns(self, rd, tmp_path):
        assert self.read(rd, tmp_path, "\n") == []

    def test_dataframe_output(self, rd, tmp_path):
        df = self.read(rd, tmp_path, "1 2\n3 4\n", DataFrame=True, columns=["a", "b"])
        pd.testing.assert_frame_equal(df, pd.DataFrame({"a": [1.0, 3.0], "b": [2.0, 4.0]}))

    def test_dataframe_keeps_only_named_leading_columns(self, rd, tmp_path):
        df = self.read(rd, tmp_path, "1 2 9\n3 4 8\n", DataFrame=True, columns=["a", "b"])
        pd.testing.assert_frame_equal(df, pd.DataFrame({"a": [1.0, 3.0], "b": [2.0, 4.0]}))

    @pytest.mark.parametrize("second", ["2 20 99", "2"])
    def test_ragged_rows_are_rejected(self, rd, tmp_path, second):
        with pytest.raises(ValueError, match="column"):
            self.read(rd, tmp_path, f"1 10\n{second}\n")

    def test_dataframe_without_column_names(self, rd, tmp_path):
        df = self.read(rd, tmp_path, "1 10\n2 100\n", DataFrame=True)
        pd.testing.assert_frame_equal(df, pd.DataFrame([[1.0, 10.0], [2.0, 100.0]]))

    def test_unknown_delimiter_is_rejected(self, rd, tmp_path):
        with pytest.raises(ValueError, match="Unknown delimiter: 'tab'"):
            self.read(rd, tmp_path, "1 2\n", delimiter="tab")


class XlrdLikeSheet:
    nrows = 2

    def row_values(self, rownum):
        return [["x"], ["key"]][rownum]


class TestExcel:
    @pytest.fixture
    def workbook(self, tmp_path):
        path = str(tmp_path / "x.xlsx")
        rows = [["note", None], ["begin", None], ["p", "q"], [1, 2], [3, 4], ["end", None]]
        pd.DataFrame(rows).to_excel(path, index=False, header=False, sheet_name="S")
        return path

    def search_cfg(self, workbook, **extra):
        return {
            "io": workbook,
            "sheet_name": "S",
            # 0-based keyword row -> 1-based first/last row of the table.
            "start_row": {"key_words": ["begin"], "transform": {"scale": 1, "shift": 2}},
            "end_row": {"key_words": ["end"], "transform": {"scale": 1, "shift": -1}},
            **extra,
        }

    def test_keyword_row_is_zero_based(self, rd, workbook):
        cfg = {"io": workbook, "sheet_name": "S", "key_words": ["begin"]}
        assert rd.from_xlsx_get_line_number_containing_keyword(cfg) == 1
        cfg["key_words"] = ["absent"]
        assert rd.from_xlsx_get_line_number_containing_keyword(cfg) is None

    def test_xlrd_style_sheets_give_the_same_numbering(self, rd):
        sheet = XlrdLikeSheet()
        assert rd.from_xlsx_get_WorkSheetRowNumberWithText(sheet, ["key"]) == 1
        assert rd.from_xlsx_get_WorkSheetRowNumberWithText(sheet, ["no"]) is None

    def test_table_between_keywords(self, rd, workbook):
        df = rd.xlsx_to_df_by_keyword_search(self.search_cfg(workbook))
        assert df.columns.tolist() == ["p", "q"]
        assert df.iloc[:2].values.tolist() == [[1, 2], [3, 4]]

    def test_columns_can_be_renamed_and_dropped(self, rd, workbook):
        column = {"names": ["only"], "drop_unwanted_columns": True}
        df = rd.xlsx_to_df_by_keyword_search(self.search_cfg(workbook, column=column))
        assert df.columns.tolist() == ["only"]

    def test_missing_keyword_is_named(self, rd, workbook):
        cfg = self.search_cfg(workbook)
        cfg["end_row"]["key_words"] = ["absent"]
        with pytest.raises(ValueError, match=r"\['absent'\] found in sheet 'S'"):
            rd.xlsx_to_df_by_keyword_search(cfg)

    def test_reader_returns_one_or_all_sheets(self, workbook):
        reader = ReadFromExcel()
        sheets = reader.from_xlsx({"io": workbook})
        assert list(sheets) == ["S"]
        one = {
            "io": workbook,
            "sheet_name": "S",
            "skiprows": 2,
            "skipfooter": 1,
            "index_col": None,
        }
        expected = [[1, 2], [3, 4]]
        assert reader.from_xlsx(one).values.tolist() == expected
        assert reader.from_xlsx({"files": {"from_xlsx": [one]}}).values.tolist() == expected


class TestCsv:
    @pytest.mark.parametrize(
        ("text", "options"),
        [
            ("a,b\n1,2\n", {"delimiter": ","}),
            ("a b\n1  2\n", {}),
            ("a\tb\n1 2\n", {"delimiter": None}),
            ("a b\n1 2\n", {"delimiter": "space"}),
        ],
    )
    def test_to_df(self, tmp_path, text, options):
        path = tmp_path / "c.csv"
        path.write_text(text)
        df = ReadFromCSV().to_df({"io": str(path), **options})
        assert df.to_dict("records") == [{"a": 1, "b": 2}]


class TestPdfDispatch:
    @pytest.mark.parametrize(
        ("entry", "module"),
        [({}, "tabula"), ({"package": None}, "tabula"), ({"package": "camelot"}, "camelot")],
    )
    def test_backend_is_selected(self, rd, monkeypatch, entry, module):
        calls = []

        def read_pdf(io, **options):
            calls.append((io, options["pages"]))
            return module

        monkeypatch.setitem(sys.modules, module, types.SimpleNamespace(read_pdf=read_pdf))
        cfg = {"files": {"from_pdf": [{"io": "f.pdf", "page": 3, **entry}]}}
        assert rd.from_pdf(cfg) == module
        assert calls == [("f.pdf", 3)]


class TestSmallReaders:
    def test_yaml_file(self, rd, tmp_path):
        path = tmp_path / "a.yml"
        path.write_text("a: 1\n")
        assert rd.read_yml_file({"io": str(path)}) == {"a": 1}

    def test_filter_is_read_from_the_file_list(self, rd):
        df = pd.DataFrame({"a": [1, 2]})
        cfg = {"files": {"from_xlsx": [{"filter": [{"column": "a", "value": 2}]}]}}
        assert rd.df_filter_by_column_values(cfg, df).to_dict("list") == {"a": [2]}

    def test_nested_value_is_set(self):
        data = {"a": {"b": 1}}
        assert DefineData().set_value_in_dictionary(data, 2, ["a", "b"]) == {"a": {"b": 2}}


class TestFractions:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("1/2", 0.5),
            ("-1/2", -0.5),
            ("1 1/2", 1.5),
            ("-1 1/2", -1.5),
            ("-0 1/2", -0.5),
            ("9  5/8", 9.625),
            (" 3/4 ", 0.75),
            ("2.5", 2.5),
        ],
    )
    def test_value(self, text, expected):
        assert FromString().convert_fraction_to_float(text) == expected

    def test_text_is_rejected(self):
        with pytest.raises(ValueError):
            FromString().convert_fraction_to_float("abc")


class TestEformat:
    def test_exponent_width_from_instance_and_class(self):
        assert NumberFormat().eformat(12345.678, 2, 3) == "1.23e004"
        assert NumberFormat.eformat(0.00012, 1, 3) == "1.2e-04"


class TestDatesToText:
    def convert(self, values, **options):
        return transform_df_datetime_to_str(pd.DataFrame({"d": values}), **options)["d"].tolist()

    def test_timestamps(self):
        dates = pd.to_datetime(["2020-01-02 03:04:05"])
        assert self.convert(dates) == ["2020-01-02 03:04:05"]
        assert self.convert(dates, date_format="%d/%m/%y") == ["02/01/20"]

    @pytest.mark.parametrize("values", [["2020-01-01", None], [None, "2020-01-01"]])
    def test_missing_dates_become_none(self, values):
        assert self.convert(pd.to_datetime(values), date_format="%Y") == [
            None if value is None else "2020" for value in values
        ]

    def test_plain_dates_and_other_columns(self):
        assert self.convert([datetime.date(2021, 5, 6)], date_format="%Y%m%d") == ["20210506"]
        assert self.convert([1, 2]) == [1, 2]
        assert self.convert([None, None]) == [None, None]

    def test_row_labels_and_the_source_are_kept(self):
        df = pd.DataFrame({"d": pd.to_datetime(["2020-01-01", "2021-01-01"])}, index=[5, 9])
        result = transform_df_datetime_to_str(df, "%Y")
        assert result["d"].to_dict() == {5: "2020", 9: "2021"}
        assert pd.api.types.is_datetime64_any_dtype(df["d"])


class TestCopyFiles:
    def test_string_filename_copies_only_that_file(self, tmp_path):
        dest = tmp_path / "out"
        dest.mkdir()
        for name in ("x", "x.csv"):
            (tmp_path / name).write_text("new")
            (dest / name).write_text("original")
        CopyAndPasteFiles().copy_files(
            {"source_dir": tmp_path, "destination_dirs": [dest], "files": "x.csv"}
        )
        assert (dest / "x").read_text() == "original"
        assert (dest / "x.csv").read_text() == "new"

    @pytest.mark.parametrize("separator", ["", "/"])
    def test_files_reach_every_destination(self, tmp_path, separator):
        for name in ("src", "one", "two"):
            (tmp_path / name).mkdir()
        (tmp_path / "src" / "f.txt").write_text("x")
        cfg = {
            "source_dir": f"{tmp_path / 'src'}{separator}",
            "destination_dirs": [f"{tmp_path / name}{separator}" for name in ("one", "two")],
            "files": ["f.txt"],
        }
        CopyAndPasteFiles().iterate_all_cfgs({"copy_cfgs": [cfg]})
        assert (tmp_path / "one" / "f.txt").read_text() == "x"
        assert (tmp_path / "two" / "f.txt").read_text() == "x"

    def test_single_destination_may_be_a_string(self, tmp_path):
        (tmp_path / "out").mkdir()
        (tmp_path / "f.txt").write_text("x")
        CopyAndPasteFiles().copy_files(
            {
                "source_dir": str(tmp_path),
                "destination_dirs": str(tmp_path / "out"),
                "files": ["f.txt"],
            }
        )
        assert (tmp_path / "out" / "f.txt").is_file()

    def test_excel_to_word_stub_accepts_no_configuration(self):
        assert TransferDataFromExcelToWord().transfer_table_from_excel_to_word() is None
