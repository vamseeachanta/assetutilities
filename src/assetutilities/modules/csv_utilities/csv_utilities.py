import pandas as pd

from assetutilities.calculations._checks import require_non_negative


class CSVUtilities:
    def router(self, cfg):
        pass

    def read_zip_file_with_latin1(self, cfg) -> pd.DataFrame:
        """Read a seekable binary CSV stream as UTF-8 with Latin-1 fallback.

        csv_utilities requires file. Optional settings are a single-character
        delimiter, a nonnegative integer nrows (None for all rows) and a
        Boolean headerless (default False).
        """
        options = cfg["csv_utilities"]
        stream = options["file"]
        if not pd.api.types.is_file_like(stream):
            raise ValueError("file must be a binary CSV stream")
        headerless = options.get("headerless", False)
        if not isinstance(headerless, bool):
            raise ValueError("csv_utilities.headerless must be a boolean")
        nrows = options.get("nrows")
        if nrows is not None:
            require_non_negative("nrows", nrows)
            if not pd.api.types.is_integer(nrows):
                raise ValueError("nrows must be an integer")
        delimiter = options.get("delimiter", ",")
        if not isinstance(delimiter, str) or len(delimiter) != 1:
            raise ValueError("delimiter must be a single character")

        kwargs = {
            "sep": delimiter,
            "header": None if headerless else "infer",
            "nrows": nrows,
            "on_bad_lines": "warn",
            "low_memory": False,
        }
        try:
            return pd.read_csv(stream, encoding="utf-8", **kwargs)
        except UnicodeDecodeError:
            stream.seek(0)
            return pd.read_csv(stream, encoding="latin-1", **kwargs)
