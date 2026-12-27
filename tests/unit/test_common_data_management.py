# ABOUTME: Tests for common/data_management.py — DataManagement class.
# ABOUTME: Covers get_filtered_df and get_transformed_df with real DataFrames.

import datetime
import os
import tempfile

import numpy as np
import pandas as pd
import pytest

from assetutilities.common.data_management import DataManagement
from assetutilities.common.transform import Transform


# ---------------------------------------------------------------------------
# DataManagement.get_filtered_df
# ---------------------------------------------------------------------------


class TestGetFilteredDf:
    """DataManagement.get_filtered_df — applies column-value filter to DataFrame."""

    def test_no_filter_key_returns_df_unchanged(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame({"col": [1, 2, 3]})
        cfg = {}  # no 'filter' key

        # Act
        result = dm.get_filtered_df(cfg, df)

        # Assert
        assert list(result["col"]) == [1, 2, 3]

    def test_filter_key_with_none_value_returns_unchanged(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame({"col": [1, 2, 3], "status": ["a", "b", "a"]})
        cfg = {"filter": None}

        # Act
        result = dm.get_filtered_df(cfg, df)

        # Assert — filter is None so no rows removed
        assert len(result) == 3

    def test_filter_single_column_value(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame(
            {"name": ["Alice", "Bob", "Alice"], "value": [10, 20, 30]}
        )
        cfg = {"filter": [{"column": "name", "value": "Alice"}]}

        # Act
        result = dm.get_filtered_df(cfg, df)

        # Assert
        assert len(result) == 2
        assert list(result["name"]) == ["Alice", "Alice"]

    def test_filter_returns_copy_not_same_object(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame({"x": [1, 2, 3]})
        cfg = {}

        # Act
        result = dm.get_filtered_df(cfg, df)

        # Assert — result is a fresh copy
        assert result is not df

    def test_filter_reduces_to_empty_if_no_match(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame({"col": ["a", "b", "c"]})
        cfg = {"filter": [{"column": "col", "value": "z"}]}

        # Act
        result = dm.get_filtered_df(cfg, df)

        # Assert
        assert len(result) == 0


# ---------------------------------------------------------------------------
# DataManagement.get_transformed_df
# ---------------------------------------------------------------------------


class TestGetTransformedDf:
    """DataManagement.get_transformed_df — applies transform config when present."""

    def test_no_transform_key_returns_df_unchanged(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame({"x": [1.0, 2.0, 3.0]})
        cfg = {}

        # Act
        result = dm.get_transformed_df(cfg, df)

        # Assert
        assert list(result["x"]) == [1.0, 2.0, 3.0]

    def test_no_transform_key_returns_copy(self):
        # Arrange
        dm = DataManagement()
        df = pd.DataFrame({"a": [10, 20]})
        cfg = {}

        # Act
        result = dm.get_transformed_df(cfg, df)

        # Assert — result is a fresh copy
        assert result is not df


# ---------------------------------------------------------------------------
# DataManagement.__init__ and router
# ---------------------------------------------------------------------------


class TestDataManagementInit:
    """DataManagement.router is a no-op stub; __init__ should succeed."""

    def test_init_returns_instance(self):
        # Act
        dm = DataManagement()

        # Assert
        assert isinstance(dm, DataManagement)

    def test_router_returns_none(self):
        # Arrange
        dm = DataManagement()
        cfg = {}

        # Act
        result = dm.router(cfg)

        # Assert — stub returns None
        assert result is None


# ---------------------------------------------------------------------------
# DataManagement.get_df_array_from_cfg
# ---------------------------------------------------------------------------


class TestGetDfArrayFromCfg:
    """DataManagement.get_df_array_from_cfg reads CSV files from the filesystem."""

    def test_single_group_reads_csv(self):
        # Arrange
        dm = DataManagement()

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "data.csv")
            df_original = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
            df_original.to_csv(csv_path, index=False)

            cfg = {
                "Analysis": {"analysis_root_folder": tmpdir},
                "data": {
                    "groups": [{"file_name": csv_path}]
                },
            }

            # Act
            result = dm.get_df_array_from_cfg(cfg)

            # Assert
            assert len(result) == 1
            key = list(result[0].keys())[0]
            loaded_df = result[0][key]
            assert list(loaded_df.columns) == ["a", "b"]
            assert list(loaded_df["a"]) == [1, 2]

    def test_invalid_file_raises_value_error(self):
        # Arrange
        dm = DataManagement()
        cfg = {
            "Analysis": {"analysis_root_folder": "/tmp"},
            "data": {
                "groups": [{"file_name": "/nonexistent_file_xyz.csv"}]
            },
        }

        # Act / Assert
        with pytest.raises(ValueError):
            dm.get_df_array_from_cfg(cfg)

    def test_label_defaults_to_basename(self):
        # Arrange
        dm = DataManagement()

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "my_data.csv")
            pd.DataFrame({"x": [1]}).to_csv(csv_path, index=False)

            cfg = {
                "Analysis": {"analysis_root_folder": tmpdir},
                "data": {
                    "groups": [{"file_name": csv_path}]
                },
            }

            # Act
            result = dm.get_df_array_from_cfg(cfg)

            # Assert — label is the basename of the file
            key = list(result[0].keys())[0]
            assert key == "my_data.csv"

    def test_explicit_label_used_when_present(self):
        # Arrange
        dm = DataManagement()

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "my_data.csv")
            pd.DataFrame({"x": [1]}).to_csv(csv_path, index=False)

            cfg = {
                "Analysis": {"analysis_root_folder": tmpdir},
                "data": {
                    "groups": [{"file_name": csv_path, "label": "custom_label"}]
                },
            }

            # Act
            result = dm.get_df_array_from_cfg(cfg)

            # Assert
            assert "custom_label" in result[0]


def test_duplicate_basenames_require_distinct_labels(tmp_path):
    groups = []
    for folder, force in [("a", 150), ("b", 50)]:
        path = tmp_path / folder / "load.csv"
        path.parent.mkdir()
        path.write_text(f"force\n{force}\n20\n")
        groups.append({"file_name": str(path)})
    cfg = {
        "Analysis": {"analysis_root_folder": str(tmp_path)},
        "data": {"groups": groups},
    }
    dm = DataManagement()
    with pytest.raises(ValueError, match="load.csv"):
        dm.get_df_array_from_cfg(cfg)
    groups[0]["label"], groups[1]["label"] = "first", "second"
    first, second = dm.get_df_array_from_cfg(cfg)
    assert first["first"]["force"].max() == 150
    assert second["second"]["force"].max() == 50


def test_csv_transform_runs_after_filtering(tmp_path):
    path = tmp_path / "force.csv"
    path.write_text("force\n150\n20\n")
    group = {
        "file_name": str(path),
        "filter": [{"column": "force", "value": 150}],
        "transform": [{"column": "force", "scale": 1000, "shift": 0}],
    }
    cfg = {
        "Analysis": {"analysis_root_folder": str(tmp_path)},
        "data": {"groups": [group]},
    }
    frames = DataManagement().get_df_array_from_cfg(cfg)
    assert frames[0]["force.csv"]["force"].tolist() == [150_000]


def _transform_cfg(tmp_path, text, transform, filters=None):
    path = tmp_path / "force.csv"
    path.write_text(text)
    group = {"file_name": str(path), "transform": transform}
    if filters:
        group["filter"] = filters
    return {
        "Analysis": {"analysis_root_folder": str(tmp_path)},
        "data": {"groups": [group]},
    }


def test_filtering_out_text_rows_leaves_numbers_to_transform(tmp_path):
    # #426 after-merge read, point 2: "-" made pandas keep force as text.
    cfg = _transform_cfg(
        tmp_path,
        "force,status\n150,keep\n-,drop\n",
        [{"column": "force", "scale": 1000, "shift": 0}],
        filters=[{"column": "status", "value": "keep"}],
    )
    frame = DataManagement().get_df_array_from_cfg(cfg)[0]["force.csv"]
    assert frame["force"].tolist() == [150_000]  # 150 x 1,000 + 0
    assert frame["status"].tolist() == ["keep"]


@pytest.mark.parametrize("cell", ["-", "1_000", "True", "1+2j", "abc"])
def test_retained_text_that_is_not_a_number_is_named(tmp_path, cell):
    cfg = _transform_cfg(
        tmp_path, f"force\n150\n{cell}\n", [{"column": "force", "scale": 1000, "shift": 0}]
    )
    with pytest.raises(ValueError, match=r"force row 1"):
        DataManagement().get_df_array_from_cfg(cfg)


def test_blank_cells_and_a_blank_column_stay_missing(tmp_path):
    cfg = _transform_cfg(
        tmp_path,
        "force,speed\n150,\n,\n3,\n",
        [{"column": "force", "scale": 1000, "shift": 2},
         {"column": "speed", "scale": 2, "shift": 0}],
    )
    frame = DataManagement().get_df_array_from_cfg(cfg)[0]["force.csv"]
    force = frame["force"].tolist()
    assert force[0] == 150_002 and force[2] == 3_002  # 150*1000+2, 3*1000+2
    assert np.isnan(force[1])
    assert frame["speed"].isna().all()


@pytest.mark.parametrize("scale, shift", [(np.int64(1000), np.int32(0)), (1000.0, 0)])
def test_numpy_integer_scale_and_shift(tmp_path, scale, shift):
    cfg = _transform_cfg(
        tmp_path, "force\n1\n2\n3\n", [{"column": "force", "scale": scale, "shift": shift}]
    )
    frame = DataManagement().get_df_array_from_cfg(cfg)[0]["force.csv"]
    assert frame["force"].tolist() == [1_000, 2_000, 3_000]


@pytest.mark.parametrize("field", ["scale", "shift"])
@pytest.mark.parametrize(
    "bad",
    [None, True, np.bool_(True), np.nan, np.inf, 1 + 2j, "1000", np.timedelta64(1, "D"),
     datetime.timedelta(days=1), datetime.datetime(2026, 1, 1), np.ma.masked],
)
def test_bad_scale_or_shift_is_refused(tmp_path, field, bad):
    item = {"column": "force", "scale": 1000, "shift": 0, field: bad}
    cfg = _transform_cfg(tmp_path, "force\n150\n", [item])
    with pytest.raises(ValueError, match=field):
        DataManagement().get_df_array_from_cfg(cfg)


@pytest.mark.parametrize(
    "cell",
    [True, np.bool_(True), 1 + 2j, np.timedelta64(1, "D"), datetime.timedelta(days=1),
     datetime.datetime(2026, 1, 1), np.inf, None, np.ma.masked],
)
def test_non_numeric_cells_in_a_frame_are_refused(cell):
    df = pd.DataFrame({"force": pd.Series([150, cell], dtype=object)})
    with pytest.raises(ValueError, match="force row 1"):
        Transform().get_transformed_df([{"column": "force", "scale": 2, "shift": 0}], df)
