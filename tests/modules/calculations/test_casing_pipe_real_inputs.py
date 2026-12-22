"""Casing yield strength and temperature refuse booleans, None and strings (#373)."""

import pytest

from assetutilities.calculations import casing_pipe as cp

BAD = [True, False, "80000", float("nan")]


@pytest.mark.parametrize("bad", BAD)
def test_pipe_yield_strength_refused(bad):
    with pytest.raises(ValueError, match="yield_strength_psi must be a positive finite number"):
        cp.CasingPipeProperties(od_in=10.0, wall_thickness_in=0.5, yield_strength_psi=bad)


@pytest.mark.parametrize("bad", BAD)
def test_wall_thickness_yield_strength_refused(bad):
    with pytest.raises(ValueError, match="yield_strength_psi"):
        cp.wall_thickness_for_design_pressure(10.0, 5000.0, yield_strength_psi=bad)


@pytest.mark.parametrize("bad", BAD)
def test_collapse_factors_refused(bad):
    with pytest.raises(ValueError, match="^yield_strength_psi"):
        cp.collapse_factors(bad)


@pytest.mark.parametrize("bad", [True, False, None, "70"])
def test_temperature_refused(bad):
    with pytest.raises(ValueError, match="^temperature_f"):
        cp.temperature_derating_factor(bad)


def test_valid_inputs_unchanged():
    pipe = cp.CasingPipeProperties(od_in=10.0, wall_thickness_in=0.5, yield_strength_psi=80_000)
    # 0.875 * 2 * 80000 * 0.5 / 10 = 7000 psi.
    assert cp.burst_pressure_rating(pipe) == pytest.approx(7000.0, rel=1e-15)
    # 1 - 0.0003 * (300 - 200) = 0.97.
    assert cp.temperature_derating_factor(300) == pytest.approx(0.97, rel=1e-15)
    assert cp.temperature_derating_factor(70) == 1.0
