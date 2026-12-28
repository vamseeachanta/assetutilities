"""Casing yield strength and temperature refuse booleans, None and strings (#373)."""

import math

import numpy as np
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


def test_inverse_barlow_int16():
    # API TR 5C3 burst, solved for wall: 10,000 * 7 / (1.75 * 80,000).
    wall = cp.wall_thickness_for_design_pressure(
        np.int16(7), np.int16(10_000), yield_strength_psi=80_000
    )
    assert wall == pytest.approx(0.5)


def test_pipe_body_area_int8():
    pipe = cp.CasingPipeProperties(np.int8(16), 0.5, yield_strength_psi=80_000)
    area = math.pi / 4 * (16**2 - 15**2)
    assert cp.axial_tensile_yield_strength(pipe) == pytest.approx(80_000 * area)


@pytest.mark.parametrize("edited", [False, True])
def test_half_precision_dimensions(edited):
    pipe = cp.CasingPipeProperties(5, np.float16(0.5), yield_strength_psi=80_000)
    if edited:
        pipe.wall_thickness_in = np.float16(0.5)
        pipe.yield_strength_psi = np.float16(60_000)
    yp = 60_000 if edited else 80_000
    ratings = cp.rate_casing_pipe(pipe)
    # API TR 5C3 burst and yield collapse at D/t = 10, then pipe-body yield.
    assert ratings.burst_psi == pytest.approx(1.75 * yp * 0.5 / 5)
    assert ratings.collapse_psi == pytest.approx(2 * yp * 9 / 100)
    assert ratings.tensile_yield_lbf == pytest.approx(yp * math.pi / 4 * (25 - 16))


def test_half_precision_service_temperature():
    pipe = cp.CasingPipeProperties(7, 0.5, yield_strength_psi=80_000)
    ratings = cp.rate_casing_pipe(pipe, np.float16(400))
    assert ratings.tensile_yield_lbf == pytest.approx(0.94 * 80_000 * math.pi / 4 * (49 - 36))


@pytest.mark.parametrize("function", [cp.temperature_derating_factor, cp.rate_casing_pipe])
def test_derating_discloses_material_assumption(function):
    doc = function.__doc__.lower()
    assert "assumption" in doc and "material" in doc
    assert "5c3" not in doc and "10400" not in doc
