# ABOUTME: Unit tests for ResultEnvelope + determinism/provenance helpers (#3282).
"""Envelope + hashing tests (no engine dependency)."""

from __future__ import annotations

import numpy as np
import pytest

from assetutilities.workflow_api.envelope import (
    ResultEnvelope,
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
