"""Conversions refuse None, strings and object arrays by name (#400).

The module docstring of ``constants.conversions`` promises ValueError for
invalid inputs. Before #400, values that are not numbers reached
``np.isfinite`` and raised a NumPy TypeError that named no argument.
"""

import numpy as np
import pytest

from assetutilities.constants import conversions as c
from assetutilities.constants._numeric import check_magnitude
from assetutilities.units.domains.energy import convert_energy_units


@pytest.mark.parametrize("fn, name", [(c.psi_to_mpa, "psi"), (c.ft_to_m, "ft"), (c.kg_to_lb, "kg")])
@pytest.mark.parametrize("value", [None, "100", b"100", "abc", np.timedelta64(100, "ns")])
def test_scalar_non_number_refused_by_name(fn, name, value):
    with pytest.raises(ValueError, match=rf"^{name} must be a real number"):
        fn(value)


@pytest.mark.parametrize(
    "array, suffix",
    [
        (np.array([1.0, None], dtype=object), r"\[1\]"),
        (np.array(["1", "2"]), r"\[0\]"),
        ([1.0, "2"], r"\[0\]"),  # NumPy turns the list into a string array
    ],
)
def test_array_non_numeric_refused_naming_element(array, suffix):
    with pytest.raises(ValueError, match=rf"^ft{suffix} must be a real number"):
        c.ft_to_m(array)


@pytest.mark.parametrize("array", [np.array([], dtype=object), np.array([1.0, 2.0], dtype=object)])
def test_object_array_refused_by_dtype(array):
    # An object array of floats is refused too: the arithmetic would run
    # element by element in Python objects, and the result dtype is object.
    with pytest.raises(ValueError, match=r"^ft must hold real numbers, got dtype object"):
        c.ft_to_m(array)


@pytest.mark.parametrize("value", [np.ma.masked, np.ma.array([100, 80], mask=[False, True])])
def test_masked_magnitude_refused(value):
    with pytest.raises(ValueError, match="^psi.*masked"):
        c.psi_to_mpa(value)


@pytest.mark.parametrize("flag", [True, np.bool_(True)])
def test_flag_in_numeric_sequence_refused_before_coercion(flag):
    with pytest.raises(ValueError, match=r"^psi\[1\] must be a real number"):
        check_magnitude("psi", [100, flag])


def test_datetime_array_refused():
    with pytest.raises(ValueError, match=r"^m\[0\] must be a real number"):
        c.m_to_ft(np.array(["2026-01-01"], dtype="datetime64[D]"))


def test_energy_domain_none_refused_by_name():
    with pytest.raises(ValueError, match="must be a real number"):
        convert_energy_units(None, "BTU", "GJ")


@pytest.mark.parametrize(
    "value",
    [
        np.array([1, 2], dtype=np.int32),
        np.array([1.0, 2.0], dtype=np.float32),
        [1, 2.5],
        np.array([], dtype=float),
    ],
)
def test_real_arrays_still_accepted(value):
    check_magnitude("x", value)


def test_real_values_unchanged():
    # 1 ft = 0.3048 m exactly (international foot).
    np.testing.assert_allclose(c.ft_to_m(np.array([1, 2])), [0.3048, 0.6096], rtol=1e-15)
    assert c.ft_to_m(np.float32(1.0)) == pytest.approx(0.3048, rel=1e-7)
