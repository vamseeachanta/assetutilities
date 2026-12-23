"""Unit conversions refuse booleans and complex numbers (#369)."""

import numpy as np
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
