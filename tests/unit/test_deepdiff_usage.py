"""Behaviour of the deepdiff call sites under deepdiff 8.x.

deepdiff 8 inserted ``_original_type`` as the third positional parameter of
``DeepDiff``, so options passed positionally land on the wrong parameters.
These tests pin the options the helpers intend to apply.
"""

from pathlib import Path

import numpy as np
import pytest
import yaml
from deepdiff import DeepDiff

from assetutilities.common.pytest_utilities import pytest_deepdiff_nested_dict
from assetutilities.common.yml_utilities import WorkingWithYAML


def test_nested_dict_equal_inputs_pass():
    pytest_deepdiff_nested_dict({"a": {"b": [1, 2]}}, {"a": {"b": [1, 2]}})


def test_nested_dict_ignores_list_order():
    pytest_deepdiff_nested_dict({"a": [1, 2, 3]}, {"a": [3, 1, 2]})


def test_nested_dict_applies_significant_digits():
    pytest_deepdiff_nested_dict({"x": 1.00000001}, {"x": 1.0})


def test_nested_dict_respects_ignore_order_false():
    with pytest.raises(AssertionError):
        pytest_deepdiff_nested_dict({"a": [1, 2]}, {"a": [2, 1]}, ignore_order=False)


def test_nested_dict_reports_real_difference():
    with pytest.raises(AssertionError):
        pytest_deepdiff_nested_dict({"a": 1}, {"a": 2})


def test_save_diff_files_writes_changed_values(tmp_path: Path):
    first = {"depth": 100, "name": "riser", "items": [1, 2]}
    second = {"depth": 120, "name": "riser", "items": [2, 1], "added": True}
    file_name1 = tmp_path / "case_a.yml"
    file_name2 = tmp_path / "case_b.yml"
    file_name1.write_text(yaml.safe_dump(first))
    file_name2.write_text(yaml.safe_dump(second))

    file_diff = DeepDiff(first, second, ignore_order=True)
    assert set(file_diff) == {"values_changed", "dictionary_item_added"}

    cfg = {"file_name1": str(file_name1), "file_name2": str(file_name2)}
    WorkingWithYAML().save_diff_files(file_diff, cfg)

    updated = list(tmp_path.glob("wwyaml_*_updated_values.yml"))
    assert len(updated) == 1
    assert updated[0].read_text().strip() == "root['depth']: 120"

    values_changed = list(tmp_path.glob("wwyaml_*_values_changed.yml"))
    assert len(values_changed) == 1
    assert yaml.safe_load(values_changed[0].read_text()) == {
        "root['depth']": {"new_value": 120, "old_value": 100}
    }

    assert len(list(tmp_path.glob("wwyaml_*_items.yml"))) == 1


def test_nested_dict_checks_repetitions():
    with pytest.raises(AssertionError):
        pytest_deepdiff_nested_dict({"LC": [10.0, 20.0]}, {"LC": [10.0, 10.0, 20.0]})


def test_approx_checks_nested_keys_in_both_directions():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    full = {"LC": {"stress": 1.0, "overload": 2.0}}
    subset = {"LC": {"stress": 1.0}}
    assert full != pytest_approx_float_dict(subset)
    assert subset != pytest_approx_float_dict(full)


def test_approx_needs_only_public_pytest_api(monkeypatch):
    import importlib
    import sys

    from assetutilities.common import pytest_utilities

    # pytest 9 no longer provides this private module.
    monkeypatch.setitem(sys.modules, "_pytest.python_api", None)
    importlib.reload(pytest_utilities)
    assert {"LC": 1.0} == pytest_utilities.pytest_approx_float_dict({"LC": 1.0})


def test_approx_refuses_mapping_in_place_of_sequence():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    expected = {"loads": [1.0, 2.0]}
    assert {"loads": {1: 999.0, 2: -50.0}} != pytest_approx_float_dict(expected)
    assert {"loads": {1: None, 2: None}} != pytest_approx_float_dict(expected)
    assert {"loads": "ab"} != pytest_approx_float_dict(expected)
    assert {"loads": 75.0} != pytest_approx_float_dict({"loads": np.array([])})
    assert {"loads": [1.0]} != pytest_approx_float_dict({"loads": 1.0})
    assert {"loads": True} != pytest_approx_float_dict({"loads": 1.0})

    flags = pytest_approx_float_dict({"flags": np.array([1.0, 0.0])})
    assert {"flags": [True, False]} != flags
    assert {"flags": [True, 0.0]} != flags
    assert {"flags": np.array([True, False])} != flags


def test_approx_refuses_array_in_place_of_nested_mapping():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    comparison = pytest_approx_float_dict({"x": {"a": 1.0, "b": 2.0}})
    actual = {"x": np.array([1.0, 2.0])}
    assert actual != comparison
    assert comparison != actual


def test_approx_array_checks_each_leaf_before_conversion():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    expected = {"table": np.array([[1.0, np.nan], [0.0, np.nan]])}
    actual = {"table": [[np.int32(1), np.nan], [np.int32(0), np.nan]]}
    assert actual != pytest_approx_float_dict(expected)
    comparison = pytest_approx_float_dict(expected, nan_ok=True)
    assert actual == comparison
    actual["table"][1][0] = np.bool_(False)
    assert actual != comparison
    assert comparison != actual

    flags = pytest_approx_float_dict({"flags": np.array([True, False])})
    assert {"flags": [np.bool_(True), False]} == flags
    assert {"flags": [True, 0]} != flags
    mixed = pytest_approx_float_dict({"flags": np.array([True, 0.0], dtype=object)})
    assert {"flags": [True, np.int32(0)]} == mixed
    assert {"flags": [1.0, False]} != mixed


@pytest.mark.parametrize(
    "actual",
    [
        np.ma.array([1.0], mask=[True]),
        np.array([np.timedelta64(1, "ns")]),
        [1 + 0j],
        [None],
    ],
)
def test_approx_array_refuses_non_real_results(actual):
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    assert {"loads": actual} != pytest_approx_float_dict({"loads": np.array([1.0])})


def test_approx_array_refuses_masked_rows_even_with_nan_ok():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    comparison = pytest_approx_float_dict(np.array([[1.0, np.nan]]), nan_ok=True)
    assert comparison != [np.ma.array([1.0, np.nan], mask=[False, True])]
    assert comparison != [[1.0, np.ma.masked]]
    masked = pytest_approx_float_dict(np.ma.array([1.0], mask=[True]))
    assert masked != [np.array(None)]


def test_approx_array_integer_difference_does_not_wrap():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    comparison = pytest_approx_float_dict(np.array([1], dtype=np.uint32), abs=1)
    assert np.array([2], dtype=np.uint32) == comparison
    assert np.array([3], dtype=np.uint32) != comparison


def test_approx_compares_nested_tables():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    result = {"table": [[1.0, 2.0], [3.0, 4.0]]}
    assert result == pytest_approx_float_dict(result)
    assert {"table": [[1.0, 2.0], [3.0, 4.5]]} != pytest_approx_float_dict(result)
    assert {"table": [[1.0, 2.0], [3.0]]} != pytest_approx_float_dict(result)
    assert {"table": np.array([[1.0, 2.0], [3.0, 4.0]])} == pytest_approx_float_dict(result)
    assert {"table": [[np.int32(1), 2], [3, 4]]} == pytest_approx_float_dict(result)
    assert {"table": [[float("nan")]]} != pytest_approx_float_dict({"table": [[float("nan")]]})
    assert {"table": [[float("nan")]]} == pytest_approx_float_dict(
        {"table": [[float("nan")]]}, nan_ok=True
    )


@pytest.mark.parametrize(
    "options",
    [
        {"rel": True},
        {"rel": -1.0},
        {"rel": "0.1"},
        {"abs": float("nan")},
        {"abs": np.timedelta64(1, "s")},
        {"abs": 1j},
        {"nan_ok": None},
        {"nan_ok": 1},
    ],
)
def test_approx_refuses_bad_tolerances(options):
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    with pytest.raises(ValueError):
        pytest_approx_float_dict({"LC": 1.0}, **options)
