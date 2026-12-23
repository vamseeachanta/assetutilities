"""Seawater properties refuse booleans, None and non-numbers (#370)."""

import pytest

from assetutilities.constants import seawater

FUNCTIONS = [
    seawater.seawater_density,
    seawater.seawater_dynamic_viscosity,
    seawater.seawater_kinematic_viscosity,
]


@pytest.mark.parametrize("fn", FUNCTIONS)
@pytest.mark.parametrize("bad", [True, False, None, "15"])
def test_temperature_refused(fn, bad):
    with pytest.raises(ValueError, match="^temperature_c must be a real number"):
        fn(bad, 35.0)


@pytest.mark.parametrize("fn", FUNCTIONS)
@pytest.mark.parametrize("bad", [True, False, None, "35"])
def test_salinity_refused(fn, bad):
    with pytest.raises(ValueError, match="^salinity_ppt must be a real number"):
        fn(15.0, bad)


def test_integer_inputs_equal_float_inputs():
    assert seawater.seawater_density(15, 35) == seawater.seawater_density(15.0, 35.0)
