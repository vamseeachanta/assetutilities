import pytest
from assetutilities.calculations.casing_pipe import (
    CasingPipeProperties,
    CasingPipeRatings,
    burst_pressure_rating,
    collapse_pressure_rating,
    axial_tensile_yield_strength,
    wall_thickness_for_design_pressure,
    temperature_derating_factor,
    rate_casing_pipe,
)

# Caller-supplied N80 yield strength [psi] (issue #225: assetutilities ships none).
YP_N80 = 80_000.0


class TestCasingPipeCalculations:
    @pytest.fixture
    def sample_pipe(self):
        return CasingPipeProperties(od_in=9.625, wall_thickness_in=0.472, yield_strength_psi=YP_N80)

    def test_burst_pressure_rating_happy_path(self, sample_pipe):
        # Barlow: 0.875 * 2 * 80000 * 0.472 / 9.625 = 6865.4545
        result = burst_pressure_rating(sample_pipe)
        assert result == pytest.approx(6865.4545, rel=1e-4)

    def test_zero_thickness_is_refused(self):
        # a zero wall gave a burst rating of 0.0 before #330
        with pytest.raises(ValueError, match="wall_thickness_in must be a positive"):
            CasingPipeProperties(od_in=9.625, wall_thickness_in=0.0, yield_strength_psi=YP_N80)

    def test_zero_od_is_refused(self):
        # a zero OD raised ZeroDivisionError in burst_pressure_rating before #330
        with pytest.raises(ValueError, match="od_in must be a positive"):
            CasingPipeProperties(od_in=0.0, wall_thickness_in=0.472, yield_strength_psi=YP_N80)

    def test_axial_tensile_yield_strength_happy_path(self, sample_pipe):
        # Area = pi/4 * (OD^2 - ID^2) = pi/4 * (9.625^2 - 8.681^2) = 13.57 in2
        # Yield force = 80000 * 13.57 = 1085600 lbf
        result = axial_tensile_yield_strength(sample_pipe)
        assert result == pytest.approx(1085788.71, rel=1e-3)

    def test_collapse_pressure_rating_happy_path(self, sample_pipe):
        # N80, D/t = 20.39 falls into Transitional or Plastic regime
        result = collapse_pressure_rating(sample_pipe)
        assert result > 0.0

    def test_wall_thickness_for_design_pressure_happy_path(self):
        result = wall_thickness_for_design_pressure(od_in=9.625, design_pressure_psi=6865.0, yield_strength_psi=YP_N80)
        assert result == pytest.approx(0.472, rel=1e-3)

    def test_temperature_derating_factor_ambient_returns_one(self):
        assert temperature_derating_factor(70.0) == 1.0
        assert temperature_derating_factor(200.0) == 1.0

    def test_temperature_derating_factor_elevated_linearly_interpolates(self):
        assert temperature_derating_factor(300.0) == pytest.approx(0.97)

    def test_temperature_derating_factor_above_last_point_refused(self):
        with pytest.raises(ValueError, match="temperature_f"):
            temperature_derating_factor(5000.0)

    def test_rate_casing_pipe_happy_path_applies_derating(self, sample_pipe):
        ratings = rate_casing_pipe(sample_pipe, temperature_f=300.0)
        assert isinstance(ratings, CasingPipeRatings)
        assert ratings.temperature_f == 300.0
        assert ratings.derating_factor == pytest.approx(0.97)
        assert ratings.burst_psi == pytest.approx(6865.4545 * 0.97, rel=1e-4)
