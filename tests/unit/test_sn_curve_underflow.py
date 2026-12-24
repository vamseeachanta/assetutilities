# ABOUTME: S-N lives at stress ranges so small that S**m underflows (#401).
# ABOUTME: Expected values come from log10 N = log10 a - m log10 S, worked by hand.
"""Underflow of ``stress_range ** m`` in :mod:`assetutilities.calculations.sn_curve`.

The largest double is 1.798e308, so a closed-form life above that is ``inf``.
"""
import math

import pytest

from assetutilities.calculations.sn_curve import (
    SNCurve,
    dnv_rp_c203_2011_d_curve,
    sn_cycles_to_failure,
)


def test_one_slope_life_beyond_the_largest_double_is_inf():
    # log10 N = 12 - 3 (-120) = 372.
    assert sn_cycles_to_failure(1e-120, SNCurve(1e12, 3.0)) == math.inf


@pytest.mark.parametrize("environment", ["air", "seawater_cp"])
def test_two_slope_life_beyond_the_largest_double_is_inf(environment):
    # Second segment: log10 N = 15.606 - 5 (-100) = 515.606.
    assert sn_cycles_to_failure(1e-100, dnv_rp_c203_2011_d_curve(environment)) == math.inf


def test_one_slope_finite_life_is_kept_when_the_power_underflows():
    # S**m = 1e-330 underflows, but log10 N = -300 - 3 (-110) = 30: N = 1e30, not inf.
    n = sn_cycles_to_failure(1e-110, SNCurve(1e-300, 3.0))
    assert n == pytest.approx(1e30, rel=1e-10)


def test_one_slope_finite_life_is_accurate_when_the_power_is_subnormal():
    # S**m = 8e-324 is held as the subnormal 1e-323; N = 8e-300 / 8e-324 = 1e24.
    n = sn_cycles_to_failure(2e-108, SNCurve(8e-300, 3.0))
    assert n == pytest.approx(1e24, rel=1e-10)


@pytest.mark.parametrize("a2, log_n", [(1e-290, 40.0), (1e-280, 45.0)])
def test_two_slope_finite_life_keeps_the_shorter_life_at_the_join(a2, log_n):
    # a1 = 1e-173, m1 = 3, knee 1e7: s_knee = 1e-60. m2 = 5, S = 1e-66, S**5 = 1e-330.
    # The join allows an intercept up to knee * s_knee**5 = 1e7 * 1e-300 = 1e-293,
    # so both a2 values are cut to 1e-293: log10 N = -293 + 330 = 37.
    curve = SNCurve(1e-173, 3.0, a2, 5.0, 1e7)
    assert log_n > 37.0  # the uncut second segment would give the longer life
    assert sn_cycles_to_failure(1e-66, curve) == pytest.approx(1e37, rel=1e-10)


def test_two_slope_finite_life_uses_a2_when_it_is_the_shorter():
    # As above with a2 = 1e-295 < 1e-293: log10 N = -295 + 330 = 35.
    curve = SNCurve(1e-173, 3.0, 1e-295, 5.0, 1e7)
    assert sn_cycles_to_failure(1e-66, curve) == pytest.approx(1e35, rel=1e-10)
