"""Unit conversions refuse booleans and complex numbers (#369)."""

import numpy as np
import pandas as pd
import pytest

from assetutilities.constants import conversions as c


@pytest.mark.parametrize("fn", [c.psi_to_mpa, c.ft_to_m, c.kg_to_lb, c.celsius_to_kelvin])
@pytest.mark.parametrize("value", [True, False, 1j, 1 + 0j])
def test_scalar_bool_and_complex_refused(fn, value):
    with pytest.raises(ValueError, match="must be a real number"):
        fn(value)


@pytest.mark.parametrize("array", [np.array([1.0, 2.0]) > 0, np.array([1 + 0j, 2 + 0j])])
def test_array_bool_and_complex_refused_naming_element(array):
    with pytest.raises(ValueError, match=r"ft\[0\] must be a real number"):
        c.ft_to_m(array)


def test_real_numbers_unchanged():
    # 1 ft = 0.3048 m exactly; 10 psi = 0.06894757293168361 MPa.
    assert c.ft_to_m(1) == 0.3048
    assert c.psi_to_mpa(10.0) == pytest.approx(0.06894757293168361, rel=1e-15)
    assert c.ft_to_m(np.int64(2)) == pytest.approx(0.6096, rel=1e-15)
    np.testing.assert_allclose(c.ft_to_m(np.array([1.0, 2.0])), [0.3048, 0.6096], rtol=1e-15)


@pytest.mark.parametrize("container", [pd.Series, pd.Index, pd.DataFrame])
def test_pandas_lengths_keep_labels_and_promote_before_conversion(container):
    # NIST SP 811 B.7.2 defines the international foot as exactly 0.3048 m.
    feet = container([1, 2], dtype="float32")
    if isinstance(feet, pd.DataFrame):
        feet.columns = ["length"]
    else:
        feet.name = "length"
    expected = feet.astype("float64") * 0.3048
    assert c.ft_to_m(feet).equals(expected)


@pytest.mark.parametrize("value", [
    pd.Series([True]), pd.Index([1j]), pd.DataFrame({"a": [1], "b": [False]}),
    pd.Series([pd.NA], dtype="Int64"), pd.DataFrame([np.inf]),
])
def test_pandas_invalid_magnitudes_refused_before_cast(value):
    with pytest.raises(ValueError, match="^ft"):
        c.ft_to_m(value)


@pytest.mark.parametrize("convert, value, expected", [
    (c.depth_to_pressure_kpa, 10, 1025 * 9.81 * 10 / 1000),  # rho g h in kPa
    (c.short_ton_to_tonne, 100, 100 * 2000 * 0.45359237 / 1000),  # NIST pound
    (c.kn_to_n, 100, 100_000),  # SI kilo
])
@pytest.mark.parametrize("vector", [False, True])
def test_half_precision_arithmetic(convert, value, expected, vector):
    x = np.array([value], dtype=np.float16) if vector else np.float16(value)
    np.testing.assert_allclose(convert(x), expected, rtol=1e-12)


@pytest.mark.parametrize("x", [np.float16(-273.25), np.array([0, -273.25], dtype=np.float16)])
def test_half_precision_below_absolute_zero(x):
    # Celsius zero is 273.15 K, so this reading would be -0.10 K.
    with pytest.raises(ValueError, match="^celsius"):
        c.celsius_to_kelvin(x)


@pytest.mark.parametrize("sequence", [[], [1, 2], (1,)])
def test_sequences_refused_before_arithmetic(sequence):
    with pytest.raises(ValueError, match="^ft"):
        c.ft_to_m(sequence)


def test_decimal_mass_in_international_pounds():
    from decimal import Decimal

    assert c.kg_to_lb(Decimal("5.0")) == pytest.approx(5 / 0.45359237)


@pytest.mark.parametrize("bad", [
    np.timedelta64(2, "ns"),
    np.timedelta64(2, "D"),
    np.ma.masked,
    np.ma.array([[1, 2], [3, 4]], mask=[[False, True], [False, True]]),
])
def test_duration_or_masked_magnitude_refused(bad):
    with pytest.raises(ValueError, match="^ft"):
        c.ft_to_m(bad)
