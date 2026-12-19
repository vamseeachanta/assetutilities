# ABOUTME: API 5C3 collapse factors, regime boundaries and continuity (#284).
# ABOUTME: Comparators: tabulated 80 ksi factors and the published 9-5/8 in rating.
"""Collapse regimes of ``casing_pipe``.

Comparators (not output of the code under test):

- The 80,000 psi collapse factors A = 3.071, B = 0.0667, C = 1955, F = 1.998,
  G = 0.0434 are the tabulated API 5C3 values for that yield strength; they are
  the same values the module carried in its former lookup table.
- The 80,000 psi D/t boundaries 13.38, 22.47 and 31.02 are the tabulated API 5C3
  regime limits for that yield strength.
- 9-5/8 in, 0.545 in wall, 80,000 psi: published burst 7,930 psi and collapse
  6,620 psi, rounded to 10 psi (issue #284).
- Conservation-type invariant: the API regime boundaries are defined where the
  adjacent regime equations give the same pressure, so collapse is continuous.
"""

import pytest

from assetutilities.calculations.casing_pipe import (
    COLLAPSE_REGIMES,
    CasingPipeProperties,
    _elastic_collapse_pressure,
    _plastic_collapse_pressure,
    _transitional_collapse_pressure,
    _yield_collapse_pressure,
    burst_pressure_rating,
    collapse_factors,
    collapse_pressure_rating,
    collapse_regime,
)


def _pipe(dt, yp=80_000.0, od=9.625):
    return CasingPipeProperties(od_in=od, wall_thickness_in=od / dt, yield_strength_psi=yp)


def test_80ksi_factors_match_tabulated_values():
    k = collapse_factors(80_000.0)
    assert k.a == pytest.approx(3.071, abs=5e-4)
    assert k.b == pytest.approx(0.0667, abs=5e-5)
    assert k.c_psi == pytest.approx(1955, abs=0.5)
    assert k.f == pytest.approx(1.998, abs=5e-4)
    assert k.g == pytest.approx(0.0434, abs=5e-5)


def test_80ksi_boundaries_match_tabulated_values():
    k = collapse_factors(80_000.0)
    assert k.dt_yield_plastic == pytest.approx(13.38, abs=5e-3)
    assert k.dt_plastic_transitional == pytest.approx(22.47, abs=5e-3)
    assert k.dt_transitional_elastic == pytest.approx(31.02, abs=5e-3)


def test_published_9_625_in_53_5_ppf_rating():
    pipe = CasingPipeProperties(od_in=9.625, wall_thickness_in=0.545, yield_strength_psi=80_000.0)
    assert collapse_regime(pipe) == "plastic"
    assert collapse_pressure_rating(pipe) == pytest.approx(6620, abs=10)
    assert burst_pressure_rating(pipe) == pytest.approx(7930, abs=10)


@pytest.mark.parametrize(
    "dt, regime",
    [(9.0, "yield"), (17.66, "plastic"), (25.0, "transitional"), (38.5, "elastic")],
)
def test_regime_selection_at_80ksi(dt, regime):
    assert collapse_regime(_pipe(dt)) == regime
    assert regime in COLLAPSE_REGIMES


@pytest.mark.parametrize("yp", [40_000.0, 55_000.0, 80_000.0, 110_000.0, 125_000.0])
def test_collapse_is_continuous_at_each_boundary(yp):
    k = collapse_factors(yp)
    pairs = [
        (k.dt_yield_plastic, _yield_collapse_pressure, _plastic_collapse_pressure),
        (k.dt_plastic_transitional, _plastic_collapse_pressure, _transitional_collapse_pressure),
    ]
    for dt, left, right in pairs:
        assert left(yp, dt) == pytest.approx(right(yp, dt), rel=1e-6)
    dt = k.dt_transitional_elastic
    assert _transitional_collapse_pressure(yp, dt) == pytest.approx(
        _elastic_collapse_pressure(dt), rel=1e-6
    )


def test_boundaries_are_ordered():
    for yp in (40_000.0, 80_000.0, 125_000.0):
        k = collapse_factors(yp)
        assert k.dt_yield_plastic < k.dt_plastic_transitional < k.dt_transitional_elastic


def test_collapse_factors_refuse_non_positive_yield():
    with pytest.raises(ValueError, match="yield_strength_psi"):
        collapse_factors(0.0)
