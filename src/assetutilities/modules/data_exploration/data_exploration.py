# Standard library imports
import copy
import datetime
import os

# Third party imports
import pandas as pd
from loguru import logger
from pandas.api.types import is_complex_dtype, is_numeric_dtype, is_string_dtype

# Reader imports
from assetutilities.common.data import ReadData
from assetutilities.common.data_management import DataManagement
from assetutilities.common.update_deep import update_deep_dictionary
from assetutilities.common.utilities import is_file_valid_func

read_data = ReadData()
dm = DataManagement()

df_statistics_columns = [
    "column",
    "data_type",
    "min",
    "max",
    "mean",
    "stdev",
    "start_value",
    "end_value",
    "row_count",
    "no_of_unique_values",
    "row_count_per_unique_values",
    "unique_values",
]


def _report_paths(cfg, df_array, *, basic):
    """Check report paths for an Analysis config and a sequence of named frames.

    Each frame has one nonblank text label. A boolean selects per-label basic
    reports or per-statistic reports and their transposes.
    """
    if not isinstance(basic, bool):
        raise ValueError("basic must be a boolean")
    labels = [next(iter(item)) for item in df_array]
    if any(not isinstance(label, str) or not label.strip() or "\x00" in label for label in labels):
        raise ValueError("group label must be nonblank text without NUL")
    if len(set(labels)) != len(labels):
        raise ValueError("duplicate group label")

    analysis = cfg["Analysis"]
    inputs = set()
    for group in cfg.get("data", {}).get("groups", []):
        found, source = is_file_valid_func(group["file_name"], analysis["analysis_root_folder"])
        if found:
            info = os.stat(source)
            inputs.add((info.st_dev, info.st_ino))

    suffixes = labels if basic else [
        name + ending for name in df_statistics_columns for ending in ("", "_T")
    ]
    paths = {}
    destinations = set()
    existing = set()
    for suffix in suffixes:
        filename = os.path.join(
            analysis["result_folder"], analysis["file_name"] + "_" + suffix + ".csv"
        )
        # Resolve aliases even before a file exists. On Windows, case alone
        # does not distinguish destinations. Existing hard links also alias.
        destination = os.path.normcase(os.path.realpath(filename))
        if destination in destinations:
            raise ValueError(f"duplicate report destination: {filename}")
        destinations.add(destination)
        if os.path.exists(filename):
            info = os.stat(filename)
            identity = (info.st_dev, info.st_ino)
            if identity in inputs:
                raise ValueError(f"Report would overwrite an input file: {filename}")
            if identity in existing:
                raise ValueError(f"duplicate report destination: {filename}")
            existing.add(identity)
        paths[suffix] = filename
    return paths


class DataExploration:
    def __init__(self) -> None:
        pass

    def router(self, cfg):
        logger.info(f"Starting {cfg['basename']} application ...")

        cfg = self.get_cfg_with_master_data(cfg)

        if cfg["type"]["df_statistics"]["flag"]:
            if cfg["type"]["df_statistics"]["df_array"]:
                self.get_df_array_statistics_summary(cfg)

        elif cfg["type"]["df_basic_statistics"]["flag"]:
            self.get_df_array_with_basic_statistics(cfg)
        else:
            logger.info("No data exploration type selected.")

        return cfg

    def get_df_array_statistics_summary(self, cfg, df_array=None):
        if df_array is None:
            df_array = dm.get_df_data(cfg)
        else:
            df_array = list(df_array)
        paths = _report_paths(cfg, df_array, basic=False)
        df_statistics_summary = {}

        for column in df_statistics_columns:
            df_statistics_summary.update({column: {}})

        for df_item in df_array:
            label = next(iter(df_item.keys()))
            df = df_item.get(label, pd.DataFrame())
            df_statistics = self.get_df_statistics(df)

            for column in df_statistics_columns:
                df_statistics_summary[column][label] = df_statistics[column].tolist()

        # Files can have different numbers of columns; the shorter ones end empty.
        df_statistics_summary = {
            column: pd.DataFrame(
                {label: pd.Series(values) for label, values in by_label.items()}
            )
            for column, by_label in df_statistics_summary.items()
        }

        df_statistics_summary_columns = self.get_df_statistics_summary_columns(
            df_statistics_summary
        )

        if "input_file" in df_statistics_summary_columns:
            raise ValueError("input_file is reserved for transposed report labels")

        for column in df_statistics_columns:
            df = df_statistics_summary[column]
            df.to_csv(paths[column], index=False)

            df_T = df.copy()
            df_T = df_T.T.copy()
            df_T.columns = df_statistics_summary_columns
            df_T["input_file"] = list(df.columns)
            df_T.to_csv(paths[column + "_T"], index=False)

    def get_df_array_with_basic_statistics(self, cfg):
        df_array = dm.get_df_data(cfg)
        cfg_df_basic_statistics = cfg["type"]["df_basic_statistics"]

        paths = _report_paths(cfg, df_array, basic=True)
        basic_statistic_array = []
        for df_item in df_array:
            label = next(iter(df_item.keys()))
            df = df_item.get(label, pd.DataFrame())
            df_statistics = self.get_df_with_basic_statistics(
                cfg_df_basic_statistics, df
            )
            filename = paths[label]

            df_statistics.to_csv(filename, index=False)

            basic_statistic_array.append({"data": filename, "label": label})

        cfg[cfg["basename"]] = {
            "df_basic_statistics": {"groups": basic_statistic_array}
        }

    def get_df_with_basic_statistics(self, cfg_df_basic_statistics, df):
        if not len(df.columns):
            return df.copy()
        if "statistic" in df.columns:
            raise ValueError("statistic is reserved for basic report labels")
        df = df.copy()
        df_column_data_types = self.get_inferred_df_data_types(df)
        df_columns = list(df.columns)

        df_statistics = pd.DataFrame(columns=df_columns)

        df_col_min_list = []
        df_col_max_list = []
        df_col_mean_list = []
        df_col_stdev_list = []

        for column_index, column in enumerate(df_columns):
            data_type = df_column_data_types[column_index]
            if data_type == "datetime":
                df[column] = pd.to_datetime(df[column])
            elif df[column].dtype == "float16":
                df[column] = df[column].astype("float64")

            if data_type in ["numeric", "datetime"]:
                df_col_min = df[column].min()
                df_col_max = df[column].max()
                df_col_mean = df[column].mean()
                df_col_stdev = df[column].std()
            else:
                df_col_min = None
                df_col_max = None
                df_col_mean = None
                df_col_stdev = None

            df_col_min_list.append(df_col_min)
            df_col_max_list.append(df_col_max)
            df_col_mean_list.append(df_col_mean)
            df_col_stdev_list.append(df_col_stdev)

        df_statistics.loc["min"] = df_col_min_list
        df_statistics.loc["max"] = df_col_max_list
        df_statistics.loc["mean"] = df_col_mean_list
        df_statistics.loc["stdev"] = df_col_stdev_list

        df_statistics["statistic"] = df_statistics.index

        if cfg_df_basic_statistics is not None and cfg_df_basic_statistics["add_to_df"]:
            df = pd.concat([df, df_statistics])
            return df
        else:
            return df_statistics

    def get_df_statistics_summary_columns(self, df_statistics_summary):
        column_df = df_statistics_summary["column"]
        df_statistics_summary_columns = []
        for i in range(0, len(column_df)):
            unique_columns = list(dict.fromkeys(column_df.iloc[i].dropna()))
            if len(unique_columns) > 1:
                logger.info(f"Column mismatch: {unique_columns}")
                column = ",".join(unique_columns)
            else:
                column = unique_columns[0]
            df_statistics_summary_columns.append(column)

        return df_statistics_summary_columns

    def get_inferred_df_data_types(self, df):
        df_columns = list(df.columns)
        if not df.columns.is_unique:
            raise ValueError("duplicate measurement columns")
        df_column_data_types = []
        for column in df_columns:
            values = df[column].dropna()
            if is_complex_dtype(values):
                raise ValueError(f"Unsupported complex measurements in {column}")
            if is_numeric_dtype(df[column]):
                column_data_type = "numeric"
            elif len(values) == 0:
                # No rows or no values, so there is nothing to infer from.
                column_data_type = None
            elif is_string_dtype(values) or all(isinstance(v, datetime.date) for v in values):
                # All values count: a first value such as "May" also reads as a date.
                try:
                    pd.to_datetime(values)
                    column_data_type = "datetime"
                except (ValueError, TypeError, OverflowError):
                    column_data_type = "string"
            else:
                column_data_type = None

            logger.debug(f"Data type for '{column}': {column_data_type}")
            df_column_data_types.append(column_data_type)

        return df_column_data_types

    def get_df_statistics(self, df):
        df = df.copy()
        df_statistics = pd.DataFrame(columns=df_statistics_columns)
        df_column_data_types = self.get_inferred_df_data_types(df)
        df_columns = list(df.columns)
        column_index = 0
        for column in df_columns:
            df_column = column
            data_type = df_column_data_types[column_index]
            row_count = len(df)
            if data_type == "datetime":
                df[column] = pd.to_datetime(df[column])
            elif df[column].dtype == "float16":
                df[column] = df[column].astype("float64")

            if data_type in ["numeric", "datetime"]:
                df_col_min = df[column].min()
                df_col_max = df[column].max()
                df_col_mean = df[column].mean()
                df_col_stdev = df[column].std()
            else:
                df_col_min = None
                df_col_max = None
                df_col_mean = None
                df_col_stdev = None

            unique_values = df[column].unique()
            no_of_unique_values = len(unique_values)
            row_count_per_unique_values = (
                row_count / no_of_unique_values if no_of_unique_values else 0
            )

            if no_of_unique_values > 20:
                unique_values = None
            else:
                unique_values = str(unique_values)

            df_col_start_value = df[column].iloc[0] if row_count else None
            df_col_end_value = df[column].iloc[-1] if row_count else None

            output_row = [
                df_column,
                data_type,
                df_col_min,
                df_col_max,
                df_col_mean,
                df_col_stdev,
                df_col_start_value,
                df_col_end_value,
                row_count,
                no_of_unique_values,
                row_count_per_unique_values,
                unique_values,
            ]
            df_statistics.loc[len(df_statistics)] = output_row

            column_index = column_index + 1

        return df_statistics

    def get_cfg_with_master_data(self, cfg):
        if "master_settings" in cfg:
            master_groups = cfg["master_settings"]["groups"]
            data_settings = cfg["data"]

            for group_index in range(0, len(data_settings["groups"])):
                group = data_settings["groups"][group_index]
                # A fresh copy each time, so one group's settings never reach the next.
                data_settings["groups"][group_index] = update_deep_dictionary(
                    copy.deepcopy(master_groups), copy.deepcopy(group)
                )

        return cfg

    def get_filtered_df(self, data_set_cfg, df):
        df = df.copy()
        if data_set_cfg.__contains__("filter"):
            df = read_data.df_filter_by_column_values(data_set_cfg.copy(), df)
        return df.copy()
