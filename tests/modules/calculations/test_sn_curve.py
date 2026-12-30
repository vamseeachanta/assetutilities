# ABOUTME: Tests of the shared S-N helper (sn_curve) and of the functions that call it.
# ABOUTME: The pinned values were computed on main before the callers used the helper (#290).
"""Tests of :mod:`assetutilities.calculations.sn_curve`.

DNV-RP-C203 (October 2011) gives equation (2.4.1) in section 2.4.3.
The D-curve rows are in Table 2-1 (air, section 2.4.4) and Table 2-2
(seawater with cathodic protection, section 2.4.5). The same constants are
in digitalmodel ``fatigue/c203_sn_tables.py`` (class D of ``BILINEAR``).
"""
import math

import pytest

from assetutilities.calculations import sn_curve
from assetutilities.calculations.riser_viv import sn_d_curve_cycles, viv_fatigue_damage
from assetutilities.calculations.scr_fatigue import (
    fatigue_damage_tdz,
    scr_sn_fatigue_life,
)
from assetutilities.calculations.sn_curve import (
    DNV_RP_C203_2011_D_LOG10,
    SNCurve,
    dnv_rp_c203_2011_d_curve,
    sn_cycles_to_failure,
)
from assetutilities.calculations.tlp_well_system import wellhead_fatigue_accumulation
from assetutilities.calculations.wellhead_fatigue import (
    sn_cycles_to_failure as wellhead_sn_cycles_to_failure,
)

LOG_A1_AIR = 12.164  # Table 2-1, D
LOG_A1_CP = 11.764  # Table 2-2, D
LOG_A2 = 15.606  # Tables 2-1 and 2-2, D


def test_curve_form_reference():
    assert "section 2.4.3, equation (2.4.1)" in sn_curve.__doc__


class TestTableValues:
    def test_d_curve_rows_match_tables_2_1_and_2_2(self):
        assert DNV_RP_C203_2011_D_LOG10["air"] == {
            "m1": 3.0, "log_a1": LOG_A1_AIR, "m2": 5.0, "log_a2": LOG_A2, "knee_cycles": 1e7,
        }
        assert DNV_RP_C203_2011_D_LOG10["seawater_cp"] == {
            "m1": 3.0, "log_a1": LOG_A1_CP, "m2": 5.0, "log_a2": LOG_A2, "knee_cycles": 1e6,
        }

    @pytest.mark.parametrize("environment", ["air", "seawater_cp"])
    def test_fatigue_limit_at_1e7_cycles_is_52_63_mpa(self, environment):
        # Tables 2-1 and 2-2 tabulate 52.63 MPa at 1e7 cycles for D.
        n = sn_cycles_to_failure(52.63, dnv_rp_c203_2011_d_curve(environment))
        assert n == pytest.approx(1e7, rel=1e-3)


class TestHandWorked:
    def test_one_slope(self):
        # N = 8000 / 20**2 = 20 cycles.
        assert sn_cycles_to_failure(20.0, SNCurve(8000.0, 2.0)) == 20.0

    def test_air_first_segment_at_100_mpa(self):
        # log N = 12.164 - 3 log 100 = 6.164 <= 7.
        n = sn_cycles_to_failure(100.0, dnv_rp_c203_2011_d_curve("air"))
        assert n == pytest.approx(10 ** 6.164, rel=1e-12)

    def test_air_second_segment_at_30_mpa(self):
        # log N1 = 12.164 - 3 log 30 = 7.733 > 7, so log N = 15.606 - 5 log 30.
        n = sn_cycles_to_failure(30.0, dnv_rp_c203_2011_d_curve("air"))
        assert n == pytest.approx(10 ** (LOG_A2 - 5 * math.log10(30.0)), rel=1e-12)

    def test_seawater_cp_second_segment_at_60_mpa(self):
        # log N1 = 11.764 - 3 log 60 = 6.430 > 6, so the m = 5 segment applies.
        n = sn_cycles_to_failure(60.0, dnv_rp_c203_2011_d_curve("seawater_cp"))
        assert n == pytest.approx(10 ** (LOG_A2 - 5 * math.log10(60.0)), rel=1e-12)


class TestNumericTypes:
    def test_numpy_scalars_accepted(self):
        # Any real number type is accepted, as in _checks (#375).
        np = pytest.importorskip("numpy")
        curve = SNCurve(np.float64(8000.0), np.int64(2))
        assert sn_cycles_to_failure(np.float32(20.0), curve) == 20.0

    def test_numpy_two_slope_matches_float(self):
        np = pytest.importorskip("numpy")
        air = dnv_rp_c203_2011_d_curve("air")
        as_numpy = SNCurve(*(np.float64(v) for v in air[:5]))
        assert sn_cycles_to_failure(np.int64(30), as_numpy) == sn_cycles_to_failure(30.0, air)

    def test_returns_float(self):
        assert type(sn_cycles_to_failure(20, SNCurve(8000, 2))) is float


class TestRefusals:
    @pytest.mark.parametrize("stress", [0.0, -1.0, math.nan, math.inf])
    def test_stress_range(self, stress):
        with pytest.raises(ValueError, match="stress_range"):
            sn_cycles_to_failure(stress, SNCurve(1e12, 3.0))

    @pytest.mark.parametrize(
        "curve, name",
        [
            (SNCurve(0.0, 3.0), "a1_stress_unit_pow_m1_cycles"),
            (SNCurve(1e12, -3.0), "m1"),
            (SNCurve(1e12, 3.0, 1e15, 0.0, 1e7), "m2"),
            (SNCurve(1e12, 3.0, 1e15, 5.0, math.nan), "knee_cycles"),
        ],
    )
    def test_curve_constants(self, curve, name):
        with pytest.raises(ValueError, match=name):
            sn_cycles_to_failure(100.0, curve)

    @pytest.mark.parametrize("bad", [True, False, None, "100"])
    def test_stress_range_not_a_number(self, bad):
        # bool is an int subclass; True used to pass as 1 (#375).
        with pytest.raises(ValueError, match="stress_range"):
            sn_cycles_to_failure(bad, SNCurve(1e12, 3.0))

    @pytest.mark.parametrize(
        "curve, name",
        [
            (SNCurve(1e12, True), "m1"),
            (SNCurve(True, 3.0), "a1_stress_unit_pow_m1_cycles"),
            (SNCurve(1e12, "3"), "m1"),
            (SNCurve(1e12, 3.0, True, 5.0, 1e7), "a2_stress_unit_pow_m2_cycles"),
            (SNCurve(1e12, 3.0, 1e15, True, 1e7), "m2"),
            (SNCurve(1e12, 3.0, 1e15, 5.0, True), "knee_cycles"),
        ],
    )
    def test_curve_constants_not_a_number(self, curve, name):
        with pytest.raises(ValueError, match=name):
            sn_cycles_to_failure(100.0, curve)

    # A NumPy duration passes numbers.Real; float() dropped its unit, so 20 ns
    # and 20000 ps gave lives a millionfold apart, and a day unit leaked
    # TypeError (PR #384 review round 2).
    DURATIONS = [("20", "ns"), ("20000", "ps"), ("2", "D")]

    @pytest.mark.parametrize("count, unit", DURATIONS)
    def test_stress_range_duration(self, count, unit):
        np = pytest.importorskip("numpy")
        with pytest.raises(ValueError, match="stress_range"):
            sn_cycles_to_failure(np.timedelta64(int(count), unit), SNCurve(8000.0, 2.0))

    def test_stress_range_datetime(self):
        # datetime64 is not numbers.Real, but the shared check refuses its
        # dtype kind as well, so the message names the field either way.
        np = pytest.importorskip("numpy")
        with pytest.raises(ValueError, match="stress_range"):
            sn_cycles_to_failure(np.datetime64(20, "ns"), SNCurve(8000.0, 2.0))

    @pytest.mark.parametrize("count, unit", DURATIONS)
    @pytest.mark.parametrize(
        "field",
        ["a1_stress_unit_pow_m1_cycles", "m1", "a2_stress_unit_pow_m2_cycles", "m2", "knee_cycles"],
    )
    def test_curve_constant_duration(self, field, count, unit):
        np = pytest.importorskip("numpy")
        valid = SNCurve(1e12, 3.0, 1e15, 5.0, 1e7)
        curve = valid._replace(**{field: np.timedelta64(int(count), unit)})
        with pytest.raises(ValueError, match=field):
            sn_cycles_to_failure(100.0, curve)

    def test_incomplete_second_segment(self):
        with pytest.raises(ValueError, match="two-slope"):
            sn_cycles_to_failure(100.0, SNCurve(1e12, 3.0, m2=5.0))

    def test_unknown_environment(self):
        with pytest.raises(ValueError, match="environment"):
            dnv_rp_c203_2011_d_curve("free_corrosion")


class TestCallersUnchanged:
    """Values computed on main before the callers used the helper (#290)."""

    def test_fatigue_damage_tdz(self):
        d = fatigue_damage_tdz([40.0, 80.0], [1e5, 2e4], [12.0, 5.0], 10 ** LOG_A1_CP, 3.0)
        assert d == pytest.approx(0.030855884863749294, rel=1e-12)

    def test_scr_sn_fatigue_life(self):
        assert scr_sn_fatigue_life(25.0, 10 ** LOG_A1_CP, 3.0) == pytest.approx(
            4646115.34017049, rel=1e-12
        )

    def test_wellhead_fatigue_accumulation(self):
        d = wellhead_fatigue_accumulation([30.0, 60.0], [1e5, 1e4], 20.0, 10 ** LOG_A1_AIR, 3.0)
        assert d == pytest.approx(0.06662945561119875, rel=1e-12)

    def test_wellhead_sn_cycles_to_failure(self):
        assert wellhead_sn_cycles_to_failure(4000.0, 1.0e14, 3.0) == 1562.5

    @pytest.mark.parametrize(
        "stress, air, cp",
        [
            (30.0, 166109215.21300647, 166109215.21300647),
            (52.63, 9996158.872685118, 9996158.872685118),
            (100.0, 1458814.2602753474, 580764.4175213112),
        ],
    )
    def test_sn_d_curve_cycles(self, stress, air, cp):
        assert sn_d_curve_cycles(stress, "air") == pytest.approx(air, rel=1e-12)
        assert sn_d_curve_cycles(stress, "seawater_cp") == pytest.approx(cp, rel=1e-12)

    def test_viv_fatigue_damage_legacy(self):
        d = viv_fatigue_damage([30e6, 100e6], [1e6, 1e5], environment="legacy_single_slope")
        assert d == pytest.approx(0.08705700475948808, rel=1e-12)

    def test_zero_stress_range_is_refused_by_name(self):
        # It raised ZeroDivisionError before; a negative range gave negative damage.
        with pytest.raises(ValueError, match="stress_range"):
            wellhead_fatigue_accumulation([0.0], [1e5], 20.0, 1e12, 3.0)
        with pytest.raises(ValueError, match="stress_range"):
            fatigue_damage_tdz([-10.0], [1e5], [12.0], 1e12, 3.0)
