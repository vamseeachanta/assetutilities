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


def test_narrow_scalars_in_surface_density():
    import numpy as np

    # EOS-80 at 20 degC and practical salinity 35 (UNESCO paper 44).
    for t, s in [(np.float16(20), 35), (np.int8(20), 35), (20, np.int8(35))]:
        assert seawater.seawater_density(t, s) == pytest.approx(1024.763005, abs=1e-6)
