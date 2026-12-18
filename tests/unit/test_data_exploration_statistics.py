# ABOUTME: Tests for the statistics of the data exploration workflow.
# ABOUTME: Covers mixed, empty and text columns, files of different width and master settings.

import pandas as pd
import pytest
from assetutilities.modules.data_exploration.data_exploration import DataExploration

COLUMNS = {"a": [1.0, 2.0, 4.0], "day": ["2020-01-01", "2020-01-02", "2020-01-03"]}


@pytest.fixture
def explore():
    return DataExploration()


@pytest.fixture
def make_cfg(tmp_path):
    def make(frames, statistics="df_statistics", **options):
        groups = []
        for label, frame in frames.items():
            frame.to_csv(tmp_path / f"{label}.csv", index=False)
            groups.append({"label": label, "file_name": f"{label}.csv"})
        kinds = {name: {"flag": False} for name in ("df_statistics", "df_basic_statistics")}
        kinds[statistics] = {"flag": True, **options}
        return {
            "basename": "data_exploration",
            "type": kinds,
            "data": {"type": "csv", "groups": groups},
            "Analysis": {
                "analysis_root_folder": str(tmp_path),
                "result_folder": str(tmp_path),
                "file_name": "run",
            },
        }

    return make


def test_statistics_of_numbers_dates_and_text(explore):
    frame = pd.DataFrame({**COLUMNS, "name": ["x", "x", "y"]})
    result = explore.get_df_statistics(frame).set_index("column")
    assert list(result["data_type"]) == ["numeric", "datetime", "string"]
    number = result.loc["a"]
    assert (number["min"], number["max"], number["row_count"]) == (1, 4, 3)
    assert number["mean"] == pytest.approx(7 / 3)
    # Sample deviation: squares of -4/3, -1/3 and 5/3 add up to 42/9.
    assert number["stdev"] == pytest.approx((42 / 9 / 2) ** 0.5)
    assert result.loc["day", "mean"] == pd.Timestamp("2020-01-02")
    assert pd.isna(result.loc["name", "mean"])
    assert (result.loc["name", "start_value"], result.loc["name", "end_value"]) == ("x", "y")
    assert result.loc["name", "row_count_per_unique_values"] == 1.5


def test_the_callers_frame_is_not_changed(explore):
    frame = pd.DataFrame(COLUMNS)
    before = frame.copy(deep=True)
    explore.get_df_statistics(frame)
    explore.get_df_with_basic_statistics({"add_to_df": True}, frame)
    pd.testing.assert_frame_equal(frame, before)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["May", "Ann"], "string"),  # the first value alone reads as a month
        ([None, "text"], "string"),
        (["2020-01-01", None], "datetime"),
        ([pd.Timestamp("2020-01-01")], "datetime"),
        ([None, None], None),
        ([float("nan")], "numeric"),
        ([], None),
        ([1, 2], "numeric"),
    ],
)
def test_column_types(explore, values, expected):
    frame = pd.DataFrame({"c": pd.Series(values, dtype=None if values else object)})
    assert explore.get_inferred_df_data_types(frame) == [expected]


def test_a_frame_without_rows_has_empty_statistics(explore):
    result = explore.get_df_statistics(pd.DataFrame(columns=["a", "b"]))
    assert list(result["column"]) == ["a", "b"]
    assert list(result["row_count"]) == [0, 0]
    assert list(result["row_count_per_unique_values"]) == [0, 0]
    assert explore.get_df_statistics(pd.DataFrame()).empty


def test_many_distinct_values_are_counted_but_not_listed(explore):
    result = explore.get_df_statistics(pd.DataFrame({"a": range(21)}))
    assert result["no_of_unique_values"].iloc[0] == 21
    assert result["unique_values"].iloc[0] is None


def test_summary_accepts_files_with_different_columns(explore, make_cfg, tmp_path):
    # A file with another number of columns used to stop the run with a ValueError.
    narrow, wide = pd.DataFrame({"a": [1, 3]}), pd.DataFrame({"b": [5], "c": [7]})
    explore.router(make_cfg({"narrow": narrow, "wide": wide}, df_array=True))
    maxima = pd.read_csv(tmp_path / "run_max.csv")
    assert maxima["wide"].tolist() == [5, 7]
    assert maxima["narrow"].iloc[0] == 3
    assert pd.isna(maxima["narrow"].iloc[1])
    transposed = pd.read_csv(tmp_path / "run_max_T.csv")
    assert list(transposed.columns) == ["a,b", "c", "input_file"]
    assert transposed["input_file"].tolist() == ["narrow", "wide"]


@pytest.mark.parametrize("add", [True, False])
def test_basic_statistics_are_written_per_file(explore, make_cfg, tmp_path, add):
    cfg = make_cfg(
        {"one": pd.DataFrame({**COLUMNS, "name": ["x", "y", "z"]})},
        "df_basic_statistics",
        add_to_df=add,
    )
    groups = explore.router(cfg)["data_exploration"]["df_basic_statistics"]["groups"]
    assert groups == [{"data": str(tmp_path / "run_one.csv"), "label": "one"}]
    written = pd.read_csv(groups[0]["data"])
    assert len(written) == (7 if add else 4)
    statistics = written[written["statistic"].notna()].set_index("statistic")
    assert float(statistics.loc["max", "a"]) == 4
    assert statistics.loc["min", "day"].startswith("2020-01-01")
    assert pd.isna(statistics.loc["mean", "name"])


def test_nothing_selected_leaves_the_configuration_alone(explore, make_cfg):
    cfg = make_cfg({"one": pd.DataFrame(COLUMNS)}, df_array=False)
    assert "data_exploration" not in explore.router(cfg)
    cfg["type"]["df_statistics"]["flag"] = False
    assert "data_exploration" not in explore.router(cfg)


def test_group_settings_do_not_reach_the_next_group(explore):
    cfg = {
        "master_settings": {"groups": {"columns": {"x": ["t"]}}},
        "data": {"groups": [{"columns": {"y": ["a"]}, "label": "one"}, {"label": "two"}]},
    }
    first, second = explore.get_cfg_with_master_data(cfg)["data"]["groups"]
    assert first == {"columns": {"x": ["t"], "y": ["a"]}, "label": "one"}
    assert second == {"columns": {"x": ["t"]}, "label": "two"}


def test_filter_is_applied_when_given(explore):
    frame = pd.DataFrame(COLUMNS)
    assert len(explore.get_filtered_df({}, frame)) == 3
    chosen = explore.get_filtered_df({"filter": [{"column": "a", "value": 2.0}]}, frame)
    assert chosen["a"].tolist() == [2.0]
