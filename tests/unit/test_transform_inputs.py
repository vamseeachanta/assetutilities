"""Regression tests for measurement arithmetic, selection and serialization."""

import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from assetutilities.common.string_utils import FromString
from assetutilities.common.transform import Transform, TransformData


def test_linear_widens_integer_arrays_before_multiplication():
    cfg = {"data": np.array([20000, 30000], dtype=np.int16), "scale": 2, "shift": 1}
    np.testing.assert_array_equal(TransformData().linear(cfg)["data"], [40001, 60001])


def test_linear_widens_dataframe_before_scaling_and_preserves_labels():
    frame = pd.DataFrame(
        [[20000, 30000]], index=["a"], columns=["P", "Q"], dtype="int16"
    )
    result = TransformData().linear({"data": frame, "scale": 2, "shift": 1})["data"]
    expected = pd.DataFrame([[40001.0, 60001.0]], index=["a"], columns=["P", "Q"])
    pd.testing.assert_frame_equal(result, expected)
    assert frame.loc["a", "P"] == 20000


@pytest.mark.parametrize("columns", [["v"], ["v", "v"]])
def test_small_velocities_survive_export(columns):
    velocities = [1.4e-10, 1.2e-11, 1.4e-15, 2.6e-15]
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
    expected = "P row" if frame and field == "data" else field
    with pytest.raises(ValueError, match=expected):
        if frame:
            df = pd.DataFrame({"P": cfg.pop("data")})
            Transform().get_transformed_df([{"column": "P", **cfg}], df)
        else:
            TransformData().linear(cfg)


def test_all_missing_observations_survive_json_export():
    df = pd.DataFrame({"P": [np.nan, np.nan]})
    rows = json.loads(Transform().dataframe_to_json(df, {"index": False}))
    assert rows == [{"P": None}, {"P": None}]


@pytest.mark.parametrize(
    "years,expected",
    [
        ([2023, 2023], {"2023": 1, "2023a": 2}),
        ([2023, 2023.0, "v"], {"2023": 1, "2023.0": 2, "v": 3}),
        ([2023, "2023", "2023a"], {"2023": 1, "2023aa": 2, "2023a": 3}),
        ([2023, 2023, "2023a"], {"2023": 1, "2023aa": 2, "2023a": 3}),
    ],
)
def test_transposed_years_get_unique_json_keys(years, expected):
    transform = Transform()
    df = pd.DataFrame({"year": years, "v": range(1, len(years) + 1)})
    cfg = {"transposed_df_column_name": {"column": "year", "drop": True}}
    transposed = transform.transpose_df(df, cfg)
    assert transform.dataframe_to_dict(transposed) == [expected]
    assert json.loads(transform.dataframe_to_json(transposed, {"index": False})) == [
        expected
    ]
    assert transposed.columns.tolist() == years


def test_submillisecond_headers_preserve_each_transposed_measurement():
    transform = Transform()
    timestamps = pd.date_range("2026-01-01", periods=3, freq="100us")
    frame = pd.DataFrame({"timestamp": timestamps, "v": [10, 90, 22]})
    cfg = {"transposed_df_column_name": {"column": "timestamp", "drop": True}}
    transposed = transform.transpose_df(frame, cfg)
    expected = [{str(stamp): value for stamp, value in zip(timestamps, frame["v"])}]
    text = transform.dataframe_to_json(transposed, {"index": False})
    assert json.loads(text) == expected
    assert transform.dataframe_to_dict(transposed) == expected
    assert transposed.columns.equals(timestamps)


def test_timestamp_and_its_epoch_text_cannot_share_a_json_key():
    stamp = pd.Timestamp("2026-01-01")
    milliseconds = str(stamp.value // 1_000_000)
    frame = pd.DataFrame([[10, 90]], columns=[stamp, milliseconds])
    assert Transform().dataframe_to_dict(frame) == [{str(stamp): 10, milliseconds: 90}]
    # Keep the pandas timestamp format when it is already unambiguous.
    assert Transform().dataframe_to_dict(frame.iloc[:, :1]) == [{milliseconds: 10}]


@pytest.mark.parametrize("setting", ["index", "orient"])
def test_json_export_rejects_invalid_options(setting):
    frame = pd.DataFrame({"depth": [42]})
    for bad in (None, np.nan, np.ma.masked, "invalid", np.timedelta64(1, "ns")):
        with pytest.raises(ValueError, match=setting):
            Transform().dataframe_to_json(frame, {setting: bad})


@pytest.mark.parametrize("field", ["scale", "shift"])
@pytest.mark.parametrize("coefficient", [[True, False], np.array([2, 3]), [1, True]])
def test_linear_rejects_broadcast_coefficients(field, coefficient):
    data = np.array([10, 20])
    cfg = {"data": data, "scale": 2, "shift": 1, field: coefficient}
    with pytest.raises(ValueError, match=field):
        TransformData().linear(cfg)
    assert cfg["data"] is data


@pytest.mark.parametrize("field", ["data", "scale", "shift"])
@pytest.mark.parametrize(
    "bad",
    [
        None,
        np.nan,
        np.inf,
        np.ma.masked,
        1 + 2j,
        "1_000",
        timedelta(days=1),
        datetime(2026, 1, 1),
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
    ],
)
def test_linear_requires_finite_real_inputs(field, bad):
    cfg = {"data": 10, "scale": 2, "shift": 1, field: bad}
    with pytest.raises(ValueError, match=field):
        TransformData().linear(cfg)


@pytest.mark.parametrize(
    "data",
    [
        np.ma.array([10, 20], mask=[False, True]),
        np.array([10, 20], dtype="timedelta64[ns]"),
        pd.Series([np.nan, np.nan]),
        pd.DataFrame({"P": [1], "Q": [True]}),
        pd.DataFrame({"P": [1], "Q": [np.inf]}),
        [np.int32(1), np.ma.masked],
        np.array([10, 2j], dtype=object),
    ],
)
def test_linear_checks_every_measurement(data):
    with pytest.raises(ValueError, match="data"):
        TransformData().linear({"data": data, "scale": 2, "shift": 1})


def test_linear_preserves_series_labels_and_array_shape_with_numpy_integers():
    series = pd.Series([20000, 10, 30000], dtype=np.int32, index=list("abc"), name="P")
    cfg = {"scale": np.int32(2), "shift": np.int32(1)}
    result = TransformData().linear({**cfg, "data": series})["data"]
    assert result.tolist() == [40001, 21, 60001]
    assert result.name == "P" and result.index.equals(series.index)
    array = series.to_numpy().reshape(3, 1)
    scaled = TransformData().linear({**cfg, "data": array})["data"]
    np.testing.assert_array_equal(scaled, [[40001], [21], [60001]])


@pytest.mark.parametrize("column", [np.timedelta64(1, "ns"), np.timedelta64(1, "D")])
def test_duration_cannot_select_a_column(column):
    cfg = {"text": "120,20", "delimiter": ",", "column": column, "data_type": "float"}
    with pytest.raises(ValueError, match="column"):
        FromString().get_value_by_delimiter(cfg)


def test_invalid_coordinates_have_no_position_in_either_axis():
    bad = [np.timedelta64(1, "ns"), np.complex128(29 + 1j), np.ma.masked, "2_9"]
    df = pd.DataFrame(
        {
            "lat": pd.Series(bad + [29] * len(bad), dtype=object),
            "lon": pd.Series([-93] * len(bad) + bad, dtype=object),
        }
    )
    result = Transform().gis_deg_to_distance(
        df, {"Latitude": "lat", "Longitude": "lon", "label": "p"}
    )
    assert result[["p_x", "p_y", "p_zone", "p_ut"]].isna().all().all()


@pytest.mark.parametrize("text", ["NaN", "inf", "2_9"])
def test_selected_measurement_must_be_finite_numeric_text(text):
    cfg = {"text": text, "delimiter": ",", "column": np.int32(1), "data_type": "float"}
    with pytest.raises(ValueError, match="field"):
        FromString().get_value_by_delimiter(cfg)


@pytest.mark.parametrize(
    "decimal,expected",
    [("0.00000000000000125", 1.25e-15), ("0.00000000000000012", 1.2e-16)],
)
def test_delimited_decimals_keep_the_precision_of_scientific_notation(
    decimal, expected
):
    cfg = {"delimiter": ",", "column": np.int32(2), "data_type": "float"}
    for token in (decimal, str(expected)):
        cfg["text"] = f"value,{token}"
        assert FromString().get_value_by_delimiter(cfg) == expected


@pytest.mark.parametrize("field", ["text", "delimiter", "data_type"])
def test_delimited_input_requires_text_settings(field):
    cfg = {"text": "42", "delimiter": ",", "column": 1, "data_type": "float"}
    for invalid in (
        None,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        np.timedelta64(1, "ns"),
    ):
        with pytest.raises(ValueError, match=field):
            FromString().get_value_by_delimiter({**cfg, field: invalid})


def test_existing_index_label_survives_default_json_export():
    df = pd.DataFrame([[10, 90]], columns=["   ", "   a"])
    assert json.loads(Transform().dataframe_to_json(df)) == [
        {"   ": 0, "   aa": 10, "   a": 90}
    ]
    assert df.columns.tolist() == ["   ", "   a"]


@pytest.mark.parametrize("orient", ["index", "columns"])
def test_submillisecond_keys_on_both_axes_retain_all_measurements(orient):
    stamps = pd.date_range("2026-01-01", periods=3, freq="100us")
    frame = pd.DataFrame({"v": [10, 90, 22]}, index=stamps)
    cfg = {"orient": orient, "index": False}
    expected = {str(t): v for t, v in zip(stamps, [10, 90, 22])}
    if orient == "index":
        expected = {key: {"v": value} for key, value in expected.items()}
    else:
        expected = {"v": expected}
    transform = Transform()
    assert transform.dataframe_to_dict(frame, cfg) == expected
    assert json.loads(transform.dataframe_to_json(frame, cfg)) == expected
    assert frame.index.equals(stamps)


def test_table_keys_use_iso_dates_for_collision_detection():
    stamp = pd.Timestamp("2026-01-01")
    iso = "2026-01-01T00:00:00.000"
    frame = pd.DataFrame([[10, 90]], columns=[stamp, iso])
    result = Transform().dataframe_to_dict(frame, {"orient": "table"})
    assert result["data"] == [{"index": 0, str(stamp): 10, iso: 90}]
    assert [field["name"] for field in result["schema"]["fields"]] == [
        "index",
        str(stamp),
        iso,
    ]
    assert frame.columns.tolist() == [stamp, iso]


@pytest.mark.parametrize(
    "orient", ["records", "index", "columns", "split", "values", "table"]
)
def test_small_measurements_round_trip_in_each_orientation(orient):
    values = [1.25e-15, 2.3e-15, -1.2e-16, 1.2345678901234567]
    frame = pd.DataFrame({"k_m2": values, "blank": np.nan})
    cfg = {"orient": orient, "index": False}
    transform = Transform()
    result = transform.dataframe_to_dict(frame, cfg)
    assert json.loads(transform.dataframe_to_json(frame, cfg)) == result
    if orient in ("split", "table"):
        result = result["data"]
    if orient == "columns":
        actual = list(result["k_m2"].values())
    elif orient in ("values", "split"):
        actual = [row[0] for row in result]
    else:
        rows = result.values() if orient == "index" else result
        actual = [row["k_m2"] for row in rows]
    assert actual == values


@pytest.mark.parametrize("setting", ["orient", "index"])
def test_dict_validates_options_before_omitting_the_index_column(setting):
    frame = pd.DataFrame({"v": [np.int32(42)]})
    for bad in (
        None,
        np.bool_(True),
        np.nan,
        np.ma.masked,
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
        1j,
        "invalid",
    ):
        with pytest.raises(ValueError, match=setting):
            Transform().dataframe_to_dict(frame, {setting: bad})
    with pytest.raises(ValueError, match="cfg"):
        Transform().dataframe_to_dict(frame, np.ma.masked)
