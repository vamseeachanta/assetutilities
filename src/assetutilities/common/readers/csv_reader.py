# ABOUTME: CSV file reading utilities using pandas.
# ABOUTME: Extracted from common/data.py ReadFromCSV class.
from __future__ import annotations

from typing import Any

import pandas as pd


class ReadFromCSV:
    def __init__(self) -> None:
        pass

    def to_df(self, cfg: dict[str, Any], file_index: int = 0) -> pd.DataFrame:
        """Read ``cfg["io"]``; no ``delimiter`` (or ``"space"``) means whitespace."""
        delimiter = cfg.get("delimiter")
        if delimiter in (None, "space", " "):
            delimiter = r"\s+"

        return pd.read_csv(cfg["io"], sep=delimiter)
