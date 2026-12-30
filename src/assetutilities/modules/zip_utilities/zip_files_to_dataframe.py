from __future__ import annotations

from typing import TYPE_CHECKING, Any
import os
import zipfile
from typing import Dict

import pandas as pd
from loguru import logger

from assetutilities.calculations._checks import require_non_negative
from assetutilities.common._validation import _blank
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
        Supply zip_utilities.file_name (a path or seekable ZIP stream),
        column_names (nonblank names or null to keep the originals) and
        nrows (a nonnegative integer or null for all rows). Only Boolean
        true reads the first row as data. Omit headerless or use Boolean
        false for a header. Quoted flags and other non-Booleans raise.
        """

        settings = cfg["zip_utilities"]
        source = settings["file_name"]
        if isinstance(source, os.PathLike):
            source = os.fspath(source)
        if _blank(source) and not pd.api.types.is_file_like(source):
            raise ValueError("file_name must be a nonblank path or ZIP stream")

        with zipfile.ZipFile(source, "r") as zf:
            members = [name for name in zf.namelist() if not name.endswith("/")]
            if not members:
                raise ValueError(f"The ZIP file '{source}' is empty.")
            return self.parse_zip_files(
                cfg, settings["column_names"], settings["nrows"], zf, members, {}, ","
            )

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
        """Read named members of an open ZIP into a dictionary keyed by stem.

        cfg may omit zip_utilities. Its headerless option must be a bool.
        Use a single separator character, a list of nonblank column names
        (None or [] keeps the originals) and a nonnegative integer row
        limit (None reads all rows).
        """
        if not isinstance(zf, zipfile.ZipFile) or zf.fp is None:
            raise ValueError("zf must be an open ZIP file")
        if not isinstance(file_list, list) or any(_blank(name) for name in file_list):
            raise ValueError("file_list must be a list of nonblank member names")
        if not isinstance(dataframe_dict, dict):
            raise ValueError("dataframe_dict must be a dictionary")

        headerless = cfg.get("zip_utilities", {}).get("headerless", False)
        if not isinstance(headerless, bool):
            raise ValueError("zip_utilities.headerless must be a boolean")
        if nrows is not None:
            require_non_negative("nrows", nrows)
            if not pd.api.types.is_integer(nrows):
                raise ValueError("nrows must be an integer")
        if not isinstance(delimiter, str) or len(delimiter) != 1:
            raise ValueError("delimiter must be a single character")
        if column_names is not None and (
            not isinstance(column_names, list) or any(_blank(name) for name in column_names)
        ):
            raise ValueError("column_names must be a list of nonblank names or null")

        options = {"delimiter": delimiter, "nrows": nrows, "headerless": headerless}
        keys = set(dataframe_dict)
        for file_to_read in file_list:
            key = os.path.splitext(os.path.basename(file_to_read))[0]
            if key in keys:
                raise ValueError(f"Duplicate ZIP table key: {key}")
            keys.add(key)
            try:
                with zf.open(file_to_read) as file:
                    df = csv_utilities.read_zip_file_with_latin1(
                        {"csv_utilities": {**options, "file": file}}
                    )

                if column_names:
                    df.columns = column_names
                dataframe_dict[key] = df

            except Exception as e:
                logger.error(f"Error opening/processing file '{file_to_read}': {e}")
                continue

        return dataframe_dict
