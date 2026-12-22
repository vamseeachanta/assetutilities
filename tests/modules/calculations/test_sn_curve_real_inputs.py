# ABOUTME: Regression tests for #375: sn_curve refuses booleans/non-reals and accepts real scalars.
# ABOUTME: Runs standalone without digitalmodel while preserving float outputs bit-for-bit.
"""Input-validation tests for :mod:`assetutilities.calculations.sn_curve` (#375)."""

from __future__ import annotations

from fractions import Fraction
import math

import numpy as np
import pytest

from assetutilities.calculations.sn_curve import (
    SNCurve,
    dnv_rp_c203_2011_d_curve,
    sn_cycles_to_failure,
)

BAD_VALUES = [True, False, None, "100", 1 + 0j, 0.0, -5.0, math.nan, math.inf, -math.inf]


class TestBooleanAndInvalidInputsRefused:
    @pytest.mark.parametrize("bad", BAD_VALUES)
    def test_stress_range_refused_naming_field(self, bad):
        with pytest.raises(ValueError, match="stress_range"):
            sn_cycles_to_failure(bad, SNCurve(1e12, 3.0))

    @pytest.mark.parametrize("bad", BAD_VALUES)
    def test_a1_refused_naming_field(self, bad):
        with pytest.raises(ValueError, match="a1_stress_unit_pow_m1_cycles"):
            sn_cycles_to_failure(100.0, SNCurve(bad, 3.0))

    @pytest.mark.parametrize("bad", BAD_VALUES)
    def test_m1_refused_naming_field(self, bad):
        with pytest.raises(ValueError, match="m1"):
            sn_cycles_to_failure(100.0, SNCurve(1e12, bad))

    @pytest.mark.parametrize("bad", [v for v in BAD_VALUES if v is not None])
    @pytest.mark.parametrize(
        "field",
        ["a2_stress_unit_pow_m2_cycles", "m2", "knee_cycles"],
    )
    def test_second_segment_fields_refused_naming_field(self, field, bad):
        kwargs = {
            "a1_stress_unit_pow_m1_cycles": 1e12,
            "m1": 3.0,
            "a2_stress_unit_pow_m2_cycles": 1e15,
            "m2": 5.0,
            "knee_cycles": 1e7,
        }
        kwargs[field] = bad
        with pytest.raises(ValueError, match=field):
            sn_cycles_to_failure(100.0, SNCurve(**kwargs))

    def test_issue_375_reproducer(self):
        with pytest.raises(ValueError, match="stress_range"):
            sn_cycles_to_failure(True, SNCurve(1e12, True))
        with pytest.raises(ValueError, match="m1"):
            sn_cycles_to_failure(100.0, SNCurve(1e12, True))


class TestRealScalarTypesAccepted:
    @pytest.mark.parametrize(
        "stress",
        [
            np.int32(20),
            np.int64(20),
            np.float32(20.0),
            np.float64(20.0),
            Fraction(20, 1),
        ],
    )
    def test_one_slope_accepts_real_stress_scalars(self, stress):
        expected = sn_cycles_to_failure(20.0, SNCurve(8000.0, 2.0))
        result = sn_cycles_to_failure(stress, SNCurve(8000.0, 2.0))
        assert isinstance(result, float)
        assert result == expected

    def test_one_slope_accepts_real_curve_constants(self):
        curve = SNCurve(np.float64(8000.0), np.int64(2))
        assert sn_cycles_to_failure(np.float32(20.0), curve) == 20.0
        fraction_curve = SNCurve(Fraction(8000, 1), Fraction(2, 1))
        assert sn_cycles_to_failure(Fraction(20, 1), fraction_curve) == 20.0

    @pytest.mark.parametrize("stress", [100.0, 30.0])
    def test_two_slope_accepts_numpy_and_exact_reals(self, stress):
        air = dnv_rp_c203_2011_d_curve("air")
        expected = sn_cycles_to_failure(stress, air)
        numpy_curve = SNCurve(
            a1_stress_unit_pow_m1_cycles=np.float64(air.a1_stress_unit_pow_m1_cycles),
            m1=np.int64(3),
            a2_stress_unit_pow_m2_cycles=np.float64(air.a2_stress_unit_pow_m2_cycles),
            m2=np.int64(5),
            knee_cycles=np.float64(air.knee_cycles),
        )
        assert sn_cycles_to_failure(np.float64(stress), numpy_curve) == expected
        assert sn_cycles_to_failure(Fraction(int(stress), 1), air) == expected
