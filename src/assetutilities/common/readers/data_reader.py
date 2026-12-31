# ABOUTME: Core data reading utilities for Excel, PDF, ASCII, and YAML files.
# ABOUTME: Extracted from common/data.py ReadData and DefineData classes.
from __future__ import annotations

import os
from functools import reduce
from typing import Any, Optional, Union
import operator

import pandas as pd
from loguru import logger


class ReadData:
    def df_filter_by_column_values(
        self, cfg: dict[str, Any], df: pd.DataFrame, file_index: int = 0
    ) -> pd.DataFrame:
        if cfg.__contains__("files"):
            filter_dict = cfg["files"]["from_xlsx"][file_index]["filter"]
        else:
            filter_dict = cfg["filter"]
        if filter_dict is not None:
            for filter_index in range(0, len(filter_dict)):
                column = filter_dict[filter_index]["column"]
                value = filter_dict[filter_index]["value"]
                df = df[df[column] == value].copy()
                df.reset_index(inplace=True, drop=True)

        return df

    def from_df_delete_unwanted_columns(
        self, df: pd.DataFrame, dropped_column_array: list[int]
    ) -> pd.DataFrame:
        df.drop(df.columns[dropped_column_array], axis=1, inplace=True)

        return df

    def from_xlsx_get_line_number_containing_keyword(self, cfg: dict[str, Any]) -> Any:
        """
        https://stackoverflow.com/questions/38056233/python-search-excel-sheet-for-specific-strings-in-a-column-and-extract-those-ro/38056526
        https://www.tutorialspoint.com/How-to-check-if-multiple-strings-exist-in-another-string-in-Python
        """
        from openpyxl import load_workbook

        wb = load_workbook(cfg["io"], data_only=True)
        try:
            sh = wb[cfg["sheet_name"]]
            keyword_row_number = self.from_xlsx_get_WorkSheetRowNumberWithText(
                sh, cfg["key_words"]
            )
        finally:
            wb.close()
        return keyword_row_number

    def _require_keyword_row(self, cfg: dict[str, Any]) -> int:
        row_number = self.from_xlsx_get_line_number_containing_keyword(cfg)
        if row_number is None:
            raise ValueError(
                f"None of the keywords {cfg['key_words']} found in sheet "
                f"{cfg['sheet_name']!r}"
            )
        return int(row_number)

    def xlsx_to_df_by_keyword_search(self, cfg: dict[str, Any]) -> pd.DataFrame:
        import pandas as pd

        cfg.update(cfg["start_row"])
        row_number_with_keyword = self._require_keyword_row(cfg)
        start_row = (
            cfg["start_row"]["transform"]["scale"] * row_number_with_keyword
            + cfg["start_row"]["transform"]["shift"]
        )
        cfg.update(cfg["end_row"])
        row_number_with_keyword = self._require_keyword_row(cfg)
        end_row = (
            cfg["end_row"]["transform"]["scale"] * row_number_with_keyword
            + cfg["end_row"]["transform"]["shift"]
        )
        number_of_rows = end_row - start_row + 1
        df = pd.read_excel(
            io=cfg["io"],
            sheet_name=cfg["sheet_name"],
            skiprows=start_row - 1,
            nrows=number_of_rows,
        )
        if cfg.__contains__("column"):
            if cfg["column"].__contains__("drop_unwanted_columns"):
                dropped_column_array = list(range(len(cfg["column"]["names"]), len(df.columns)))
                df = self.from_df_delete_unwanted_columns(df, dropped_column_array)
            if cfg["column"].__contains__("names"):
                df.columns = cfg["column"]["names"]

        return df

    def superseded_xlsx_to_df_by_keyword_search(self, data: dict[str, Any]) -> pd.DataFrame:
        """Read ``RowsToRead`` rows of ``SheetName`` starting ``RowsToSkip`` rows after
        the first row that holds one of ``KeyWords``.

        An .xlsx or .xlsm workbook is read with openpyxl, a dependency. A legacy .xls
        workbook needs the optional package xlrd. digitalmodel's VIV fatigue reader
        calls this method, so it was repaired rather than removed (#254).
        """
        file_name = str(data["FileName"])
        if file_name.lower().endswith(".xls"):
            try:
                import xlrd
            except ImportError as exc:
                raise ImportError(
                    f"{file_name}: a legacy .xls workbook needs the optional package "
                    "xlrd; save it as .xlsx, which openpyxl reads"
                ) from exc
            sheet = xlrd.open_workbook(file_name).sheet_by_name(data["SheetName"])
            rows = [sheet.row_values(rownum) for rownum in range(sheet.nrows)]
        else:
            import openpyxl

            workbook = openpyxl.load_workbook(file_name, read_only=True, data_only=True)
            try:
                rows = [list(row) for row in workbook[data["SheetName"]].iter_rows(values_only=True)]
            finally:
                workbook.close()

        KeyWordRowNumber = next(
            (n for n, row in enumerate(rows) if any(k in row for k in data["KeyWords"])),
            None,
        )
        if KeyWordRowNumber is None:
            raise Exception("Error in keyword provided for search criteria")

        StartRowNumber = KeyWordRowNumber + data["RowsToSkip"]
        EndRowNumber = KeyWordRowNumber + data["RowsToSkip"] + data["RowsToRead"]
        df = pd.DataFrame(rows[StartRowNumber:EndRowNumber])

        # Assign columns
        if data["Columns"] is not None:
            if data["Columns"] == "1st Row":
                df.columns = df.iloc[0]
                df.drop([0], inplace=True)
                df.reset_index(inplace=True)
            elif len(data["Columns"]) <= len(df.columns):
                AdditionalColumns = list(range(len(data["Columns"]), len(df.columns)))
                df.columns = data["Columns"] + AdditionalColumns
            else:
                df.columns = data["Columns"][0 : len(df.columns)]

        return df

    def from_xlsx_get_WorkSheetRowNumberWithText(
        self, sh: Any, KeyWordArray: list[str]
    ) -> Optional[int]:
        """
        Objective: To obtain the row number of the worksheet with specified keyword(s)
        """
        # xlrd sheets expose row_values(); openpyxl worksheets iterate over rows.
        # Row numbers are 0-based for both, as the start/end shifts expect.
        if hasattr(sh, "row_values"):
            rows: Any = (sh.row_values(rownum) for rownum in range(0, sh.nrows))
        else:
            rows = sh.iter_rows(values_only=True)
        for rownum, row in enumerate(rows):
            if any(keyword in row for keyword in KeyWordArray):
                return rownum
        return None

    def read_yml_file(self, data: dict[str, Any]) -> dict[str, Any]:
        import yaml

        with open(data["io"]) as ymlfile:
            data_as_dictionary = yaml.safe_load(ymlfile)

        return data_as_dictionary

    def extract_from_dictionary(self, data_dictionary: dict[str, Any], map_list: list[str]) -> Any:
        return reduce(operator.getitem, map_list, data_dictionary)

    def key_chain(self, data: Any, *args: Any, default: Any = None) -> Any:
        for key in args:
            if isinstance(data, dict):
                data = data.get(key, default)
            elif isinstance(data, (list, tuple)) and isinstance(key, int):
                try:
                    data = data[key]
                except IndexError:
                    return default
            else:
                return default
        return data

    def from_pdf(self, cfg: dict[str, Any], file_index: int = 0) -> Any:
        if cfg["files"]["from_pdf"][file_index].__contains__("package"):
            if cfg["files"]["from_pdf"][file_index]["package"] in [None, "tabula"]:
                df = self.from_pdf_tabula(cfg, file_index)
            elif cfg["files"]["from_pdf"][file_index]["package"] == "camelot":
                df = self.from_pdf_camelot(cfg, file_index)
        else:
            df = self.from_pdf_tabula(cfg, file_index)

        return df

    def from_pdf_tabula(self, cfg: dict[str, Any], file_index: int = 0) -> Any:
        import tabula

        df = tabula.read_pdf(
            cfg["files"]["from_pdf"][file_index]["io"],
            pages=cfg["files"]["from_pdf"][file_index]["page"],
            multiple_tables=True,
        )
        return df

    def from_pdf_camelot(self, cfg: dict[str, Any], file_index: int = 0) -> Any:
        import camelot  # type: ignore[import-not-found]

        df = camelot.read_pdf(
            cfg["files"]["from_pdf"][file_index]["io"],
            pages=cfg["files"]["from_pdf"][file_index]["page"],
            suppress_stdout=False,
        )
        logger.info(df)
        return df

    def update_extension_of_filename(self) -> None:
        # TODO add facility to update file extension from one to another
        pass

    def from_ascii_file_get_line_number_containing_keywords(self, cfg: dict[str, Any]) -> list[int]:

        all_lines_as_strings = self.from_ascii_file_get_lines_as_string_arrays(cfg)
        keyword_line_numbers = self.get_array_rows_containing_keywords(
            all_lines_as_strings, cfg["line"]["key_words"], cfg
        )

        return keyword_line_numbers

    def get_array_rows_containing_keywords(
        self,
        array: list[Any],
        key_words: list[str],
        cfg: Optional[dict[str, Any]] = None,
    ) -> list[Any]:
        if cfg is None:
            cfg = {}
        keyword_line_numbers = []
        for rownum in range(0, len(array)):
            if any(keyword in array[rownum] for keyword in key_words):
                keyword_line_numbers.append(rownum + 1)

        cfg_transform = None
        if cfg.__contains__("line") and cfg["line"].__contains__("transform"):
            cfg_transform = cfg["line"]["transform"]
        if cfg.__contains__("transform"):
            cfg_transform = cfg["transform"]

        if cfg_transform is not None:
            keyword_line_numbers = [
                keyword_line_number * cfg_transform["scale"] + cfg_transform["shift"]
                for keyword_line_number in keyword_line_numbers
            ]

        return keyword_line_numbers

    def from_ascii_file_get_value(self, cfg: dict[str, Any]) -> Any:

        from assetutilities.common.string_utils import FromString

        lines = self.from_ascii_file_get_lines_as_string_arrays(cfg)
        records = [line for line in lines if line.strip()]
        if len(records) != 1:
            raise ValueError(f"Expected one record for scalar extraction, got {len(records)}")
        return FromString().get_value_by_delimiter(
            {**cfg["filter"], "text": records[0].rstrip("\r\n")}
        )

    def from_ascii_file_get_structured_data_delimited_white_space(
        self, cfg: dict[str, Any]
    ) -> Union[pd.DataFrame, list[Any]]:
        import pandas as pd

        all_lines_as_strings = self.from_ascii_file_get_lines_as_string_arrays(cfg)
        all_lines_float_objects: list[list[Any]] = []
        if cfg.get("delimiter", "space") != "space":
            raise ValueError(f"Unknown delimiter: {cfg['delimiter']!r}")
        for line in all_lines_as_strings:
            line_string_objects = line.split()
            if not line_string_objects:
                continue  # blank lines carry no columns
            if all_lines_float_objects and len(line_string_objects) != len(
                all_lines_float_objects[0]
            ):
                raise ValueError("Expected the same number of columns in every row")
            try:
                all_lines_float_objects.append(
                    [float(item) for item in line_string_objects]
                )
            except ValueError:  # a non-numeric token: keep the row as text
                all_lines_float_objects.append(line_string_objects)

        if cfg.get("DataFrame", False):
            columns = cfg.get("columns")
            if columns is not None and all_lines_float_objects:
                width = len(columns)
                if width < len(all_lines_float_objects[0]):
                    all_lines_float_objects = [row[:width] for row in all_lines_float_objects]
            return pd.DataFrame(all_lines_float_objects, columns=columns)
        return [list(column) for column in zip(*all_lines_float_objects)]

    def from_ascii_file_get_lines_as_string_arrays(self, cfg: dict[str, Any]) -> list[str]:

        all_lines = []
        if isinstance(cfg["io"], list):
            cfg["io"] = "".join(cfg["io"])

        with open(cfg["io"]) as f:
            for line in f:
                all_lines.append(line)

        # An explicit start_line wins over lines_from_end.
        default_start_line = 1
        if "lines_from_end" in cfg:
            default_start_line = len(all_lines) - cfg["lines_from_end"] + 1

        if isinstance(cfg.get("start_line"), (list, tuple)):
            if not cfg["start_line"]:
                raise ValueError("No matching start_line found")
            start_line = cfg["start_line"][0]
        else:
            start_line = cfg.get("start_line", default_start_line)

        if isinstance(cfg.get("end_line"), (list, tuple)):
            if not cfg["end_line"]:
                raise ValueError("No matching end_line found")
            end_line = cfg["end_line"][0]
        else:
            end_line = cfg.get("end_line", len(all_lines))

        start_line = int(start_line) if start_line is not None else 1
        end_line = int(end_line) if end_line is not None else len(all_lines)

        start_line = max(start_line, 1)
        end_line = max(0, min(end_line, len(all_lines)))

        return all_lines[start_line - 1 : end_line]

    def get_file_list_from_folder(
        self, folder_with_file_type: str, with_path: bool = True, with_extension: bool = True
    ) -> list[str]:

        import glob

        file_list = []
        for file in glob.glob(folder_with_file_type):
            file_list.append(file)
        if with_path:
            if with_extension:
                return file_list
            else:
                file_list = [os.path.splitext(file)[0] for file in file_list]
                return file_list
        else:
            if with_extension:
                file_list = [os.path.basename(file) for file in file_list]
                return file_list
            else:
                file_list = [
                    os.path.splitext(os.path.basename(file))[0] for file in file_list
                ]
                return file_list


class DefineData:
    def empty_data_frame(self, columns: Any = None) -> pd.DataFrame:
        import pandas as pd

        data_frame = pd.DataFrame(columns=columns)
        return data_frame

    def set_value_in_dictionary(
        self,
        data_dictionary: dict[str, Any],
        value: Any,
        map_list: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        read_data = ReadData()
        # TODO Custom define maplist here
        read_data.extract_from_dictionary(data_dictionary, map_list[:-1])[
            map_list[-1]
        ] = value

        return data_dictionary
