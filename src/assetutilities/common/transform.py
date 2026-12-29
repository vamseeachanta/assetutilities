# ABOUTME: DataFrame transformation, GIS conversion, and data format utilities.
# ABOUTME: Extracted from common/data.py Transform, TransformData, and PandasChainedAssignent classes.
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Optional, Union

import numpy as np
import pandas as pd
from loguru import logger

from assetutilities.calculations._checks import require_finite


class Transform:
    def numpy_interp(
        self,
    ) -> None:
        # TODO Add for when the x and y are in ascending or descending order to handle correct interpolation
        pass

    def gis_deg_to_distance(self, df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
        """Project finite degree pairs or numeric text in the UTM domain.

        The configuration names the two columns and the output prefix.
        A rejected coordinate leaves all four position fields missing.
        """
        import utm

        longitude_column = cfg["Longitude"]
        latitude_column = cfg["Latitude"]
        x_array = []
        y_array = []
        zone_array = []
        ut_array = []
        for df_row in range(0, len(df)):
            try:
                coordinates = []
                for column in (latitude_column, longitude_column):
                    value = df[column].iloc[df_row]
                    if isinstance(value, str):
                        value = pd.to_numeric(value, errors="coerce")
                    coordinates.append(require_finite(column, value))
                x, y, zone, ut = utm.from_latlon(*coordinates)
            except (TypeError, ValueError):
                # A missing or non-numeric coordinate, or one outside the UTM
                # range (utm's OutOfRangeError is a ValueError), has no position.
                x, y, zone, ut = (None, None, None, None)
            x_array.append(x)
            y_array.append(y)
            zone_array.append(zone)
            ut_array.append(ut)

        df[cfg["label"] + "_x"] = x_array
        df[cfg["label"] + "_y"] = y_array
        df[cfg["label"] + "_zone"] = zone_array
        df[cfg["label"] + "_ut"] = ut_array
        return df

    def gis_distance_to_deg(self) -> None:
        # TODO
        pass

    def dataframe_to_dataframe(
        self, df: pd.DataFrame, cfg: Optional[dict[str, Any]] = None
    ) -> pd.DataFrame:
        df_transposed = self.transpose_df(df, cfg)
        df_transposed = self.add_column_to_df(df_transposed, cfg)

        return df_transposed

    def dataframe_to_dict(
        self, df: Optional[pd.DataFrame], cfg: Optional[dict[str, Any]] = None
    ) -> Union[dict[str, Any], list[Any]]:
        """Decode the same DataFrame and options as dataframe_to_json.

        Omit the extra index column. A missing frame returns an empty dict.
        """
        if cfg is None:
            cfg = {}
        if not isinstance(cfg, Mapping):
            raise ValueError("cfg must be a mapping")
        if not isinstance(cfg.get("index", False), bool):
            raise ValueError("index must be a boolean")
        text = self.dataframe_to_json(df, {**cfg, "index": False})
        return json.loads(text) if text else {}

    def df_JSON_strings_values_to_dict(
        self, df: Optional[pd.DataFrame], cfg_settings: dict[str, Any]
    ) -> Optional[pd.DataFrame]:
        if df is not None:
            if cfg_settings.__contains__("json_transformation"):
                for column in cfg_settings["json_transformation"]["columns"]:
                    json_array = []
                    for df_row in range(0, len(df)):
                        json_array.append(json.loads(df.iloc[df_row][column]))
                    df[column] = json_array

        return df.copy() if df is not None else None

    def dataframe_to_json(
        self, df: Optional[pd.DataFrame], cfg: Optional[dict[str, Any]] = None
    ) -> str:
        """Export a DataFrame or return an empty string for None.

        The optional mapping selects a pandas JSON orientation and a boolean
        index flag for the extra index column. Missing cells become null.
        Preserve finite floats and disambiguate colliding object keys on a copy.
        """
        if cfg is None:
            cfg = {}
        if not isinstance(cfg, Mapping):
            raise ValueError("cfg must be a mapping")
        orient = cfg.get("orient", "records")
        if not isinstance(orient, str) or orient not in (
            "records",
            "columns",
            "index",
            "split",
            "values",
            "table",
        ):
            raise ValueError("orient must be a pandas JSON orientation")
        index = cfg.get("index", True)
        if not isinstance(index, bool):
            raise ValueError("index must be a boolean")
        if df is None:
            return ""
        if not isinstance(df, pd.DataFrame):
            raise ValueError("df must be a DataFrame or None")
        df = df.copy(deep=False)
        if index:
            df.insert(0, "   ", df.index, allow_duplicates=True)

        date_format = "iso" if orient == "table" else "epoch"
        if orient == "table":
            schema = pd.io.json.build_table_schema(df)
            names = [field["name"] for field in schema["fields"][: df.index.nlevels]]
            df = df.reset_index(names=names, allow_duplicates=True)

        # Probe the keys with pandas' date format, without sending any
        # measurements through its fixed decimal precision writer.
        axes = (1, 0) if orient in ("index", "columns") else (1,)
        for axis in axes:
            labels = df.axes[axis]
            if labels.is_unique and labels.inferred_type == "string":
                continue
            keys = []
            if labels.is_unique:
                encoded = pd.Series(index=labels, dtype=object).to_json(
                    orient="index", date_format=date_format, double_precision=15
                )
                keys = list(json.loads(encoded))
            if len(keys) != len(labels):
                keys = list(map(str, labels))
                if len(set(keys)) != len(keys):
                    keys = self.transform_list_to_unique_list(
                        {"list": keys, "transform_character": "trailing_alphabet"}
                    )
            elif orient in ("split", "values"):
                continue
            df = df.set_axis(keys, axis=axis, copy=False)

        # Python's JSON encoder round-trips floats even when significant
        # digits lie beyond pandas' limit of 15 decimal places.
        data = df.astype(object).where(df.notna() & ~df.isin([np.inf, -np.inf]), None)
        if orient == "table":
            for field, key in zip(schema["fields"], data.columns):
                field["name"] = key
            if "primaryKey" in schema:
                schema["primaryKey"] = list(data.columns[: len(names)])
            payload = {"schema": schema, "data": data.to_dict("records")}
        elif orient == "values":
            payload = data.to_dict("split")["data"]
        else:
            payload = data.to_dict("dict" if orient == "columns" else orient)
        return json.dumps(
            payload,
            separators=(",", ":"),
            allow_nan=False,
            # Keep pandas' representation for dates and other non-JSON scalars.
            default=lambda value: json.loads(
                pd.Series([value], dtype=object).to_json(
                    orient="values", date_format=date_format
                )
            )[0],
        )

    def df_transform_repeat_columns_to_unique_columns(
        self, df: pd.DataFrame, transform_character: str = "trailing_alphabet"
    ) -> pd.DataFrame:
        df = df.copy()
        old_columns = list(df.columns)
        cfg = {"list": old_columns, "transform_character": transform_character}
        new_columns = self.transform_list_to_unique_list(cfg)
        df.columns = new_columns
        return df

    def transform_list_to_unique_list(self, cfg: dict[str, Any]) -> list[str]:
        """Make string keys from column labels using the requested padding style."""
        old_list = [str(label) for label in reversed(cfg["list"])]
        new_list = old_list.copy()
        transform_character = cfg["transform_character"]
        if transform_character not in (
            "trailing_space",
            "leading_space",
            "leading_alphabet",
            "trailing_alphabet",
        ):
            raise ValueError(f"Unknown transform_character {transform_character!r}")
        for list_index in range(0, len(old_list)):
            list_element = old_list[list_index]
            padding_count = new_list.count(list_element) - 1
            if padding_count > 0:
                character = " " if transform_character.endswith("_space") else "a"
                candidate = list_element
                # Pad further while the result is already taken: ["x", "x", "xa"]
                # must not produce a second "xa".
                while candidate in new_list:
                    padding = character * padding_count
                    if transform_character.startswith("leading_"):
                        candidate = padding + list_element
                    else:
                        candidate = list_element + padding
                    padding_count += 1
                new_list[list_index] = candidate

        new_list.reverse()
        return new_list

    def add_column_to_df(
        self, df: Optional[pd.DataFrame], cfg: Optional[dict[str, Any]]
    ) -> Optional[pd.DataFrame]:
        if df is not None and cfg is not None:
            add_column_to_transposed_df = cfg.get("add_column_to_transposed_df", None)
            if add_column_to_transposed_df is not None:
                location = add_column_to_transposed_df["location"]
                header = add_column_to_transposed_df["header"]
                values = add_column_to_transposed_df["values"]
                df = df.copy()
                df.insert(loc=location, column=header, value=values)

        return df

    def transpose_df(
        self, df: Optional[pd.DataFrame], cfg: Optional[dict[str, Any]]
    ) -> Optional[pd.DataFrame]:
        df_transposed = df
        if df is not None and cfg is not None:
            transposed_df_column_name = cfg.get("transposed_df_column_name", None)
            if transposed_df_column_name is not None:
                transpose_df_columns = df[transposed_df_column_name["column"]].tolist()
                if transposed_df_column_name["drop"]:
                    df = df.drop(transposed_df_column_name["column"], axis=1)
                df_transposed = df.T.copy()
                df_transposed.columns = transpose_df_columns
        return df_transposed

    def dataframe_to_html(
        self,
        df: Optional[pd.DataFrame] = None,
        cfg_settings: Optional[dict[str, Any]] = None,
    ) -> Union[str, dict[str, Any]]:
        if cfg_settings is None:
            cfg_settings = {}
        if df is None:
            import pandas as pd

            df = pd.DataFrame(
                {
                    "name": ["Somu", "Kiku", "Amol", "Lini"],
                    "physics": [68, 74, 77, 78],
                    "chemistry": [84, 56, 73, 69],
                    "algebra": [78, 88, 82, 87],
                }
            )
        index = cfg_settings.get("index", True)
        justify = cfg_settings.get("justify", "center")
        classes = cfg_settings.get(
            "classes",
            "table table-bordered table-responsive-sm table-sm table-striped table-condensed",
        )
        max_cols = cfg_settings.get("max_cols", None)

        if (not cfg_settings.__contains__("json_transformation")) or (
            cfg_settings["json_transformation"] is None
        ):
            html = df.to_html(
                index=index, justify=justify, classes=classes, max_cols=max_cols
            )
            thead = cfg_settings.get("thead", '<thead class="thead-light">')
            html = html.replace("<thead>", thead)
            return html
        else:
            for column in cfg_settings["json_transformation"]["columns"]:
                json_array = []
                for df_row in range(0, len(df)):
                    import pandas as pd

                    try:
                        temp_df = pd.DataFrame.from_dict(
                            df.iloc[df_row][column], orient="columns"
                        )
                    except ValueError:  # scalar values: read the dict row-wise instead
                        temp_df = pd.DataFrame.from_dict(
                            df.iloc[df_row][column], orient="index"
                        )
                    html = self.dataframe_to_html(temp_df)
                    json_array.append(html)
                df[column] = json_array

            df_dict = self.dataframe_to_dict(df)
            return df_dict

    def convert_numpy_types_to_native_python_types(
        self, cfg: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        if cfg["datatype"] is dict:
            for key in cfg["data"].keys():
                if isinstance(cfg["data"][key], (np.generic, np.ndarray)):
                    value = cfg["data"][key]
                    cfg["data"][key] = value.item() if value.size == 1 else value.tolist()
            return cfg["data"]
        else:
            logger.warning("data types not supported")
        return None

    def get_transformed_df(
        self, cfg_transform: list[dict[str, Any]], df: pd.DataFrame
    ) -> pd.DataFrame:
        """Replace each named column by ``value * scale + shift``.

        Accepted inputs: ``scale`` and ``shift`` are finite real numbers,
        NumPy integers and floats included. A cell is a finite real number or
        text that pandas reads as one (a column keeps text when another row,
        such as ``-``, is not a number, even after a filter removes that row).
        A blank cell (float NaN, as ``read_csv`` gives it) stays missing.
        Booleans, NumPy booleans, masked entries, None, durations, dates,
        complex values, infinity and malformed text raise ``ValueError``
        naming the field, or the column and row.
        """
        transformed_df = df.copy()
        df_columns = list(df.columns)
        for transform_item in cfg_transform:
            column = transform_item["column"]
            if column in df_columns:
                scale = require_finite("scale", transform_item["scale"])
                shift = require_finite("shift", transform_item["shift"])
                original = list(transformed_df[column])
                parsed = list(
                    pd.to_numeric(
                        pd.Series(original, dtype=object).map(
                            lambda v: v if isinstance(v, str) else np.nan
                        ),
                        errors="coerce",
                    )
                )
                values = []
                for row, (item, number) in enumerate(zip(original, parsed)):
                    if isinstance(item, float) and np.isnan(item):
                        values.append(np.nan)  # blank cell: no value to scale
                        continue
                    if isinstance(item, str):
                        if np.isnan(number):
                            raise ValueError(
                                f"{column} row {row} must be a number, got {item!r}"
                            )
                        item = number
                    value = require_finite(f"{column} row {row}", item)
                    values.append(value * scale + shift)
                transformed_df[column] = values

        return transformed_df


class TransformData:
    def __init__(self) -> None:
        pass

    def get_transformed_data(self, cfg: dict[str, Any]) -> None:
        calculate_function = getattr(self, cfg["type"])
        calculate_function(cfg)

    def linear(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Scale and shift finite real data using finite real scalar coefficients.

        Accept a scalar, flat list, NumPy array, Series or DataFrame. Validate
        measurements before arithmetic and widen integers to avoid wraparound.
        """
        scale = require_finite("scale", cfg["scale"])
        shift = require_finite("shift", cfg["shift"])
        data = cfg["data"]
        if isinstance(data, list):
            result = [require_finite("data", item) * scale + shift for item in data]
        elif isinstance(data, pd.DataFrame):
            values = data.astype(object).map(lambda item: require_finite("data", item))
            result = values * scale + shift
        elif isinstance(data, (np.ndarray, pd.Series)):
            if data.dtype.kind in "iuf" and not np.ma.is_masked(data):
                values = data.astype(float, copy=False)
                if not np.isfinite(values).all():
                    raise ValueError("data must contain only finite numbers")
            else:
                items = data.flat if isinstance(data, np.ndarray) else data
                values = np.fromiter(
                    (require_finite("data", item) for item in items), dtype=float
                ).reshape(data.shape)
                if isinstance(data, pd.Series):
                    values = pd.Series(values, index=data.index, name=data.name)
            result = values * scale + shift
        else:
            result = require_finite("data", data) * scale + shift
        cfg["data"] = result
        return cfg


class PandasChainedAssignent:
    def __init__(self, chained: Optional[str] = None) -> None:
        acceptable = [None, "warn", "raise"]
        assert chained in acceptable, "chained must be in " + str(acceptable)
        self.swcw = chained

    def __enter__(self) -> "PandasChainedAssignent":
        import pandas as pd

        self.saved_swcw = pd.options.mode.chained_assignment
        pd.options.mode.chained_assignment = self.swcw
        return self

    def __exit__(self, *args: Any) -> None:
        import pandas as pd

        pd.options.mode.chained_assignment = self.saved_swcw
