"""wall_thickness_for_design_pressure refuses a wall of OD/2 or more (#374)."""

import pytest

from assetutilities.calculations import casing_pipe as cp


@pytest.mark.parametrize(
    "pressure_psi",
    [
        200_000.0,  # t = 200000 * 10 / 140000 = 14.29 in for a 10 in OD
        70_000.0,  # 0.875 * 80000: t = 5 in, exactly OD/2
    ],
)
def test_wall_of_half_od_or_more_refused(pressure_psi):
    with pytest.raises(ValueError, match="design_pressure_psi .* od_in / 2"):
        cp.wall_thickness_for_design_pressure(10.0, pressure_psi, yield_strength_psi=80_000)


def test_wall_below_half_od_unchanged():
    # t = 5000 * 10 / (0.875 * 2 * 80000) = 0.35714285714285715 in.
    assert cp.wall_thickness_for_design_pressure(
        10.0, 5000.0, yield_strength_psi=80_000
    ) == pytest.approx(0.35714285714285715, rel=1e-15)
    # Just below the limit, the result is a valid pipe.
    t = cp.wall_thickness_for_design_pressure(10.0, 69_999.0, yield_strength_psi=80_000)
    assert t < 5.0
    cp.CasingPipeProperties(od_in=10.0, wall_thickness_in=t, yield_strength_psi=80_000)
