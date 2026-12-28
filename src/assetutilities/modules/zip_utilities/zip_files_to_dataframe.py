from __future__ import annotations

from typing import TYPE_CHECKING, Any
import os
import zipfile
from typing import Dict

import pandas as pd
from loguru import logger

from assetutilities.modules.csv_utilities.csv_utilities import CSVUtilities

if TYPE_CHECKING:
    from zipfile import ZipFile

csv_utilities = CSVUtilities()


class ZipFilestoDf:
    def __init__(self) -> None:
        pass

    def router(self, cfg: dict[str, Any]) -> None:
        pass

    def zip_file_to_dataframe(self, cfg: dict[str, Any]) -> Dict[str, pd.DataFrame]:
        """
        Return DataFrames keyed by unique member stems.
        Set zip_utilities.headerless to true to read the first row as data.
        The column_names key is required. Set it to null to keep the names
        from the CSV reader, or supply a list to rename the columns.
        """

        column_names = cfg["zip_utilities"]["column_names"]
        zip_file_name_with_path = cfg["zip_utilities"]["file_name"]
        nrows = cfg["zip_utilities"]["nrows"]

        with zipfile.ZipFile(zip_file_name_with_path, "r") as zf:
            files_in_zip = zf.namelist()
            file_list = [name for name in files_in_zip if not name.endswith("/")]

            # check if file_list is empty
            if not file_list:
                raise ValueError(f"The ZIP file '{zip_file_name_with_path}' is empty.")

            dataframe_dict: dict[str, pd.DataFrame] = {}
            delimiter = ","
            dataframe_dict = self.parse_zip_files(
                cfg, column_names, nrows, zf, file_list, dataframe_dict, delimiter
            )

        return dataframe_dict

    def parse_zip_files(
        self,
        cfg: dict[str, Any],
        column_names: list[str] | None,
        nrows: int | None,
        zf: ZipFile,
        file_list: list[str],
        dataframe_dict: dict[str, pd.DataFrame],
        delimiter: str,
    ) -> dict[str, pd.DataFrame]:
        keys = set(dataframe_dict)
        for file_to_read in file_list:
            key = os.path.splitext(os.path.basename(file_to_read))[0]
            if key in keys:
                raise ValueError(f"Duplicate ZIP table key: {key}")
            keys.add(key)
            try:
                with zf.open(file_to_read) as file:
                    cfg["csv_utilities"] = {}
                    cfg["csv_utilities"]["file"] = file
                    cfg["csv_utilities"]["delimiter"] = delimiter
                    cfg["csv_utilities"]["nrows"] = nrows
                    cfg["csv_utilities"]["headerless"] = cfg["zip_utilities"].get(
                        "headerless", False
                    )
                    df = csv_utilities.read_zip_file_with_latin1(cfg)

                if column_names:
                    df.columns = column_names
                dataframe_dict[key] = df

            except Exception as e:
                logger.error(f"Error opening/processing file '{file_to_read}': {e}")
                continue

        return dataframe_dict
