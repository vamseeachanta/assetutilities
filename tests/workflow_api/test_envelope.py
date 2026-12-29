# ABOUTME: Unit tests for ResultEnvelope + determinism/provenance helpers (#3282).
"""Envelope + hashing tests (no engine dependency)."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from assetutilities.workflow_api import ResultLocator, extract_result
from assetutilities.workflow_api.envelope import (
    ResultEnvelope,
    _encode_result,
    code_version,
    compute_reproducible,
    input_hash,
    make_provenance,
    result_hash,
)


def _envelope() -> ResultEnvelope:
    return ResultEnvelope(
        workflow_id="data_exploration",
        status="ok",
        result={"kind": "files", "outputs": [{"basename": "a.csv", "sha256": "ab", "size": 3}]},
        provenance=make_provenance("deadbeef", data_as_of="2026-06-28T00:00:00Z"),
        determinism={"result_hash": "cafe", "reproducible": None},
        confidence=None,
        warnings=["w1"],
    )


def test_envelope_roundtrip():
    env = _envelope()
    restored = ResultEnvelope.from_dict(env.to_dict())
    assert restored == env
    assert restored.to_dict() == env.to_dict()


def test_input_hash_excludes_volatile_keys():
    base = {"basename": "data_exploration", "type": {"flag": True}}
    a = dict(base, Analysis={"file_name": "x", "start_time": "t1"}, default={"a": 1}, cfg_array=[1])
    b = dict(base, Analysis={"file_name": "y", "start_time": "t2"}, default={"a": 2}, cfg_array=[9])
    assert input_hash(a) == input_hash(b)


def test_input_hash_changes_on_real_input():
    a = {"basename": "data_exploration", "type": {"flag": True}}
    b = {"basename": "data_exploration", "type": {"flag": False}}
    assert input_hash(a) != input_hash(b)


def test_result_hash_files_content_sensitive():
    p1 = {"kind": "files", "outputs": [{"basename": "a.csv", "sha256": "11"},
                                       {"basename": "b.csv", "sha256": "22"}]}
    p2 = {"kind": "files", "outputs": [{"basename": "a.csv", "sha256": "11"},
                                       {"basename": "b.csv", "sha256": "22"}]}
    p3 = {"kind": "files", "outputs": [{"basename": "a.csv", "sha256": "11"},
                                       {"basename": "b.csv", "sha256": "99"}]}  # one byte changed
    assert result_hash(p1) == result_hash(p2)
    assert result_hash(p1) != result_hash(p3)


def test_result_hash_files_location_independent():
    # Same basenames + contents, reordered + with extra location metadata (size)
    # that must NOT affect the hash.
    p1 = {"kind": "files", "outputs": [{"basename": "a.csv", "sha256": "11", "size": 1},
                                       {"basename": "b.csv", "sha256": "22", "size": 2}]}
    p2 = {"kind": "files", "outputs": [{"basename": "b.csv", "sha256": "22", "size": 999},
                                       {"basename": "a.csv", "sha256": "11", "size": 888}]}
    assert result_hash(p1) == result_hash(p2)


def test_provenance_code_version_shape():
    cv = code_version("assetutilities")
    assert set(cv.keys()) == {"package_version", "git_sha"}
    prov = make_provenance("abc")
    assert set(prov["code_version"].keys()) == {"package_version", "git_sha"}
    assert prov["input_hash"] == "abc"
    assert prov["standard_revisions"] == []


def test_code_version_parameterized_by_package():
    # Unknown package degrades to package_version None (not a raise), proving the
    # parameter is honored rather than hardcoded to assetutilities.
    cv = code_version("this_package_does_not_exist_xyz")
    assert cv["package_version"] is None


def test_reproducible_not_hardcoded_default_none():
    assert compute_reproducible(lambda: "h", "h", verify=False) is None


def test_reproducible_computed_true_and_false():
    assert compute_reproducible(lambda: "same", "same", verify=True) is True
    assert compute_reproducible(lambda: "drift", "same", verify=True) is False


def test_reproducibility_checks_entire_array():
    def digest(values):
        return result_hash({"kind": "in_memory", "value": values})

    values = np.full(1200, 0.8)
    changed = values.copy()
    changed[600] = 1.4
    first = digest(values)
    assert compute_reproducible(lambda: digest(changed), first, True) is False
    assert first == digest(values.copy())
    assert first != digest(values.reshape(30, 40))
    assert first != digest(values.view(np.int64))


def test_result_hash_refuses_unsupported_objects():
    with pytest.raises(TypeError):
        result_hash({"kind": "in_memory", "value": object()})


@pytest.mark.parametrize(
    "value, changed, text",
    [
        (date(2026, 1, 1), date(2026, 1, 2), "2026-01-01"),
        (datetime(2026, 1, 1), datetime(2026, 1, 1, microsecond=1), "2026-01-01T00:00:00"),
        (time(12, 30), time(12, 31), "12:30:00"),
        (b"\x00\xff", b"\x00\xfe", "00ff"),
        (Path("a.csv"), Path("b.csv"), "a.csv"),
        (Decimal("1.00000000000000001"), Decimal("1"), "1.00000000000000001"),
        (pd.Timestamp(1), pd.Timestamp(2), "1970-01-01T00:00:00.000000001"),
    ],
)
def test_result_hash_distinguishes_scalars_from_text(value, changed, text):
    def digest(item):
        return result_hash({"kind": "in_memory", "value": {"x": item}})

    first = digest(value)
    assert first == digest(value)
    assert first != digest(changed)
    assert first != digest(text)
    assert first != digest(str(value))


def test_result_hash_includes_dataframe_labels_types_and_hidden_rows():
    def digest(frame):
        return result_hash({"value": frame})

    frame = pd.DataFrame({"x": range(1200), "when": pd.Timestamp(1)})
    first = digest(frame)
    assert first == digest(frame.copy())
    assert first != digest(frame.rename(columns={"x": "y"}))
    assert first != digest(frame.rename(index={600: -1}))
    assert first != digest(frame.astype({"x": "float64"}))
    frame.loc[600, "x"] = -1
    assert first != digest(frame)


def test_result_hash_preserves_missing_cells_in_duplicate_columns():
    frame = pd.DataFrame([[pd.NA, pd.NaT]], columns=["x", "x"], dtype=object)
    first = result_hash({"value": frame})
    frame.iat[0, 0] = None
    assert first != result_hash({"value": frame})


@pytest.mark.parametrize("position", ["column", "index", "columns"])
def test_categorical_order_and_unused_categories_affect_reproducibility(position):
    def digest(categories, ordered=True):
        risk = pd.Categorical(["low", "high"], categories=categories, ordered=ordered)
        frame = pd.DataFrame({"risk": [1, 2], "missing": [np.nan, np.nan]})
        if position == "column":
            frame["risk"] = risk
        else:
            setattr(frame, position, risk)
        payload, _ = extract_result({"x": frame}, ResultLocator(kind="in_memory", key="x"), ".")
        return result_hash(payload)

    first = digest(["low", "high"])
    assert not compute_reproducible(lambda: digest(["high", "low"]), first, True)
    assert first == digest(["low", "high"], ordered=np.bool_(True))
    assert first != digest(["low", "high"], ordered=False)
    assert first != digest(["low", "high", "unknown"])


def test_missing_categorical_column_retains_category_dtype():
    def digest(dtype):
        categories = pd.Index([1, 2], dtype=dtype)
        frame = pd.DataFrame({"risk": pd.Categorical([None, None], categories=categories)})
        return result_hash({"value": frame})

    assert digest(np.int32) != digest(np.int64)


@pytest.mark.parametrize("axis", ["index", "columns"])
def test_multiindex_level_metadata_affects_reproducibility(axis):
    def digest(categories, ordered=True):
        risk = pd.Categorical(["low", "high"], categories=categories, ordered=ordered)
        frame = pd.DataFrame({"load": np.array([1, 2], dtype=np.int32), "missing": [np.nan] * 2})
        labels = pd.MultiIndex.from_arrays([["A", "A"], risk], names=["site", "risk"])
        setattr(frame, axis, labels)
        payload, _ = extract_result({"x": frame}, ResultLocator(kind="in_memory", key="x"), ".")
        return result_hash(payload)

    first = digest(["low", "high"])
    assert compute_reproducible(lambda: digest(["high", "low"]), first, True) is False
    assert first == digest(["low", "high"])
    assert first != digest(["low", "high"], ordered=False)
    assert first != digest(["low", "high", "unknown"])


def test_interval_hash_preserves_both_endpoints_and_closure():
    interval = pd.Interval(0, 2)
    values = (
        interval, pd.Interval(1, 2), pd.Interval(0, 3), pd.Interval(0, 2, closed="left"),
        str(interval), _encode_result(interval),
    )
    assert len({result_hash({"value": value}) for value in values}) == len(values)


def test_period_hash_preserves_ordinal_and_frequency():
    month = pd.Period("2026-01", freq="M")
    values = (
        month, month + 1, pd.Period("2026-01", freq="2M"), str(month), _encode_result(month),
    )
    assert len({result_hash({"value": value}) for value in values}) == len(values)


@pytest.mark.parametrize("position", ["column", "index"])
def test_elapsed_time_hash_preserves_exact_value_and_unit(position):
    def digest(ticks, unit):
        elapsed = pd.to_timedelta(ticks, unit=unit).as_unit(unit)
        frame = pd.DataFrame({"elapsed": elapsed})
        if position == "index":
            frame = frame.set_index("elapsed")
        payload, _ = extract_result({"x": frame}, ResultLocator(kind="in_memory", key="x"), ".")
        return result_hash(payload)

    first = digest([0, 1], "s")
    assert compute_reproducible(lambda: digest([0, 1], "s"), first, True)
    assert first != digest([0, 1_000_000_000], "ns")
    assert digest([0, 1_000_000_000], "ns") != digest([0, 1_000_000_001], "ns")
    assert digest([None, None], "s") != digest([None, None], "ns")


def test_timedelta_scalar_hash_has_distinct_type_and_resolution():
    coarse = pd.Timedelta(1, unit="s").as_unit("s")
    fine = coarse.as_unit("ns")
    lookalike = json.loads(json.dumps(_encode_result(coarse)))
    values = (coarse, fine, str(coarse), coarse.asm8, lookalike)
    assert len({result_hash({"value": value}) for value in values}) == len(values)


@pytest.mark.parametrize(
    "value",
    [date(2026, 1, 1), datetime(2026, 1, 1), time(12, 30), b"abc", np.array([7], dtype="u1")],
)
def test_nested_mapping_cannot_impersonate_a_result(value):
    def digest(item):
        return result_hash({"value": [{"sample": item}]})

    # A user can supply any tag, including the exact current array encoding.
    mapping = json.loads(json.dumps(_encode_result(value)))
    assert not compute_reproducible(lambda: digest(mapping), digest(value), True)
    # Escaping the tag must not cause a collision with an already escaped key.
    escaped = {"_" + key: item for key, item in mapping.items()}
    assert digest(mapping) != digest(escaped)


@pytest.mark.parametrize("missing", [None, "", "  ", False])
def test_missing_hash_is_not_reproducible(missing):
    assert compute_reproducible(lambda: missing, missing, True) is False


def test_relative_path_needs_no_basename():
    output = {"relative_path": "run/a.csv", "sha256": "a" * 64}
    before = result_hash({"kind": "files", "outputs": [output]})
    output["basename"] = "a.csv"
    assert result_hash({"kind": "files", "outputs": [output]}) == before


def test_masked_entry_is_refused_not_hashed_as_fill():
    # tobytes writes the fill value in place of a masked entry, so the missing
    # 1.4 would otherwise hash like a measured 0.0 and pass reproducibility.
    missing = np.ma.array([0.8, 1.4], mask=[0, 1], fill_value=0.0)
    measured = np.ma.array([0.8, 0.0], mask=[0, 0], fill_value=0.0)
    with pytest.raises(ValueError, match="masked"):
        result_hash({"kind": "in_memory", "value": missing})
    with pytest.raises(ValueError, match="masked"):
        result_hash({"kind": "in_memory", "value": np.ma.masked})
    # A masked array with no masked entry hashes exactly like its data.
    plain = result_hash({"kind": "in_memory", "value": np.array([0.8, 0.0])})
    assert result_hash({"kind": "in_memory", "value": measured}) == plain


def test_complete_named_columns_hash_like_their_data():
    table = np.genfromtxt(
        StringIO("time,load\n0,1\n1,2\n"), delimiter=",", names=True, usemask=True,
    )
    assert result_hash({"kind": "in_memory", "value": table}) == result_hash(
        {"kind": "in_memory", "value": table.data}
    )


@pytest.mark.parametrize("masked", [False, True])
def test_reordered_columns_hash_in_logical_order(masked):
    table = np.genfromtxt(
        StringIO("time,load\n0,1\n1,2\n"), delimiter=",", names=True, usemask=masked,
    )
    view = table[["load", "time"]]
    payload, _ = extract_result({"x": view}, ResultLocator(kind="in_memory", key="x"), ".")
    packed = np.array([(1.0, 0.0), (2.0, 1.0)], dtype=[("load", float), ("time", float)])
    assert result_hash(payload) == result_hash(dict(payload, value=packed))
    assert result_hash(payload) != result_hash(dict(payload, value=table))
    if masked:
        view.mask["load"] = True
        with pytest.raises(ValueError, match="masked"):
            result_hash(payload)


def test_nested_field_views_ignore_unselected_bytes():
    dtype = np.dtype([("time", "i4"), ("unused", "i4"), ("load", "f8")])
    view = dtype[["load", "time"]]
    data = np.zeros(1, dtype=[("sensors", view, (2,))])
    data["sensors"]["load"][0, 0] = np.nan
    before = result_hash({"value": data})
    data["sensors"].view(dtype)["unused"] = np.int32(7)
    assert result_hash({"value": data}) == before
    data["sensors"]["time"][0, 1] = np.int32(7)
    assert result_hash({"value": data}) != before


@pytest.mark.parametrize("rows", [",1\n1,2", "0,1\n1,", "0,\n1,"])
def test_named_columns_refuse_any_missing_measurement(rows):
    table = np.genfromtxt(
        StringIO(f"time,load\n{rows}\n"), delimiter=",", names=True, usemask=True,
    )
    with pytest.raises(ValueError, match="masked"):
        result_hash({"kind": "in_memory", "value": table})


def test_nested_mask_fields_distinguish_nan_from_missing():
    data = np.array([(0, (np.nan,))], dtype=[("time", np.int32), ("sensor", [("load", float)])])
    table = np.ma.array(data, mask=False)
    assert result_hash({"value": table}) == result_hash({"value": data})
    table.mask["sensor"]["load"] = True
    with pytest.raises(ValueError, match="masked"):
        result_hash({"value": table})


@pytest.mark.parametrize(
    "value",
    [np.int32(7), np.arange(3, dtype=np.int32), np.array([np.nan]), np.array([20], "m8[ns]")],
)
def test_numpy_values_hash_by_bytes_and_dtype(value):
    first = result_hash({"kind": "in_memory", "value": value})
    assert first == result_hash({"kind": "in_memory", "value": value.copy()})


def test_duration_unit_is_part_of_the_hash():
    ns = result_hash({"kind": "in_memory", "value": np.array([20], "m8[ns]")})
    ps = result_hash({"kind": "in_memory", "value": np.array([20_000], "m8[ps]")})
    assert ns != ps


@pytest.mark.parametrize(
    "record",
    [
        {"relative_path": "run/a.csv", "sha256": None},
        {"relative_path": "run/a.csv", "sha256": ""},
        {"relative_path": "run/a.csv", "sha256": "   "},
        {"relative_path": "run/a.csv", "sha256": False},
        {"relative_path": "run/a.csv", "sha256": float("nan")},
        {"relative_path": "run/a.csv"},
        {"relative_path": "", "sha256": "a" * 64},
        {"relative_path": None, "sha256": "a" * 64},
        {"sha256": "a" * 64},
        "run/a.csv",
    ],
)
def test_missing_file_evidence_is_refused(record):
    with pytest.raises(ValueError):
        result_hash({"kind": "files", "outputs": [record]})


def test_declared_file_must_be_emitted_before_verification(tmp_path):
    locator = ResultLocator(kind="files", outputs=["report.csv"])
    payload, warnings = extract_result({}, locator, str(tmp_path))
    assert "no files" in warnings[0]
    with pytest.raises(ValueError, match="outputs"):
        result_hash(payload)

    # An actual zero-byte file still supplies content evidence.
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "report.csv").touch()
    payload, warnings = extract_result({}, locator, str(tmp_path))
    assert not warnings
    first = result_hash(payload)
    assert compute_reproducible(lambda: result_hash(payload), first, True)


def test_omitted_file_outputs_cannot_be_hashed():
    with pytest.raises(ValueError, match="outputs"):
        result_hash({"kind": "files"})


_INVALID_CONTAINERS = [
    None, False, np.bool_(True), np.ma.masked, np.nan, np.int32(1), 1j,
    timedelta(days=1), datetime(2026, 1, 1), np.timedelta64(20, "ns"),
    np.datetime64("2026-01-01"), "report.csv", (),
]


@pytest.mark.parametrize("payload", _INVALID_CONTAINERS, ids=repr)
def test_result_hash_requires_a_payload_dict(payload):
    with pytest.raises(ValueError, match="payload"):
        result_hash(payload)


@pytest.mark.parametrize("outputs", [*_INVALID_CONTAINERS, {}], ids=repr)
def test_file_outputs_require_a_nonempty_sequence_of_records(outputs):
    with pytest.raises(ValueError, match="outputs"):
        result_hash({"kind": "files", "outputs": outputs})
