"""Regression tests for measurement arithmetic, selection and serialization."""

import json

import numpy as np
import pandas as pd
import pytest

from assetutilities.common.string_utils import FromString
from assetutilities.common.transform import Transform, TransformData


def test_linear_widens_integer_arrays_before_multiplication():
    cfg = {"data": np.array([20000, 30000], dtype=np.int16), "scale": 2, "shift": 1}
    np.testing.assert_array_equal(TransformData().linear(cfg)["data"], [40001, 60001])


@pytest.mark.parametrize("columns", [["v"], ["v", "v"]])
def test_small_velocities_survive_export(columns):
    velocities = [1.4e-10, 1.2e-11]
    df = pd.DataFrame([[v] * len(columns) for v in velocities], columns=columns)
    rows = json.loads(Transform().dataframe_to_json(df, {"index": False}))
    assert [row["v"] for row in rows] == velocities
    assert [row["v"] for row in Transform().dataframe_to_dict(df)] == velocities


@pytest.mark.parametrize("column", [0, -1, 4, True, np.bool_(True), 1.5, "1"])
@pytest.mark.parametrize("delimiter", [",", " "])
def test_column_selection_requires_one_based_integer(column, delimiter):
    cfg = {
        "text": delimiter.join(["120", "20", "5"]),
        "delimiter": delimiter,
        "column": column,
        "data_type": "float",
    }
    with pytest.raises(ValueError, match="column"):
        FromString().get_value_by_delimiter(cfg)


def test_duplicate_measurements_survive_dict_export():
    df = pd.DataFrame([[10, 90]], columns=["P", "P"])
    assert Transform().dataframe_to_dict(df) == [{"P": 10, "Pa": 90}]
    assert df.columns.tolist() == ["P", "P"]


def test_boolean_coordinates_have_no_position():
    df = pd.DataFrame({"lat": [True, 29], "lon": [-93, np.bool_(False)]})
    result = Transform().gis_deg_to_distance(
        df, {"Latitude": "lat", "Longitude": "lon", "label": "p"}
    )
    assert result[["p_x", "p_y", "p_zone", "p_ut"]].isna().all().all()


@pytest.mark.parametrize(
    "field,bad",
    [
        ("scale", False),
        ("shift", np.bool_(True)),
        ("data", [True, False]),
        ("data", np.array([True, False])),
        ("data", [1, np.bool_(False)]),
    ],
)
@pytest.mark.parametrize("frame", [False, True])
def test_linear_transforms_refuse_booleans(field, bad, frame):
    cfg = {"data": [10, 20], "scale": 2, "shift": 1, field: bad}
    expected = "P row" if field == "data" else field
    with pytest.raises(ValueError, match=expected if frame else "bool"):
        if frame:
            df = pd.DataFrame({"P": cfg.pop("data")})
            Transform().get_transformed_df([{"column": "P", **cfg}], df)
        else:
            TransformData().linear(cfg)


def test_all_missing_observations_survive_json_export():
    df = pd.DataFrame({"P": [np.nan, np.nan]})
    rows = json.loads(Transform().dataframe_to_json(df, {"index": False}))
    assert rows == [{"P": None}, {"P": None}]
