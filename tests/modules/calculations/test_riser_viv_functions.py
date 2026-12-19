# ABOUTME: Unit tests for riser VIV and hydrodynamics calculation module.
# ABOUTME: Covers drag, Strouhal, reduced velocity, lock-in, fatigue, and natural frequency.
"""Tests for riser_viv module — VIV, drag, fatigue, and effective tension.

Reference values from:
- Blevins (1990) Flow-Induced Vibrations — Strouhal, Griffin curve constants
- BP riser drag data correlations (smooth/rough cylinder)
- Shear7 manual — mode shape natural frequency formula
- TNE011-1, TNE012-1 internal paper reference values
"""
import math
import pytest

from assetutilities.calculations.riser_viv import (
    drag_coefficient_smooth_cylinder,
    drag_coefficient_bundle,
    strouhal_frequency,
    reduced_velocity,
    viv_amplitude_response,
    viv_lock_in,
    sn_d_curve_cycles,
    viv_fatigue_damage,
    effective_tension,
    riser_natural_frequency,
)


# ---------------------------------------------------------------------------
# Drag coefficient — smooth cylinder
# ---------------------------------------------------------------------------

class TestDragCoefficientSmooth:
    def test_subcritical_regime(self):
        """Re ~ 1e4: Cd should be close to 1.2."""
        Cd = drag_coefficient_smooth_cylinder(Re=1e4)
        assert 0.9 < Cd < 1.5

    def test_critical_regime(self):
        """Re ~ 5e5: Cd drops (drag crisis ~0.3-0.5)."""
        Cd = drag_coefficient_smooth_cylinder(Re=5e5)
        assert 0.1 < Cd < 0.7

    def test_supercritical_regime(self):
        """Re ~ 1e7: Cd recovers to ~0.5-0.7."""
        Cd = drag_coefficient_smooth_cylinder(Re=1e7)
        assert 0.3 < Cd < 1.0

    def test_returns_positive(self):
        for Re in (1e3, 1e5, 1e6, 1e8):
            assert drag_coefficient_smooth_cylinder(Re) > 0

    def test_invalid_re_raises(self):
        with pytest.raises(ValueError):
            drag_coefficient_smooth_cylinder(Re=0)


# ---------------------------------------------------------------------------
# Drag coefficient — riser bundle (BP correlations)
# ---------------------------------------------------------------------------

class TestDragCoefficientBundle:
    def test_single_riser_same_as_smooth(self):
        """Bundle of 1 should return the smooth cylinder drag."""
        Re = 1e4
        Cd_single = drag_coefficient_smooth_cylinder(Re=Re)
        Cd_bundle = drag_coefficient_bundle(Re=Re, n_risers=1, pitch_diameter_ratio=1.0)
        assert Cd_bundle == pytest.approx(Cd_single, rel=0.05)

    def test_bundle_higher_than_single(self):
        """Bundle interference increases effective drag."""
        Re = 1e4
        Cd_single = drag_coefficient_bundle(Re=Re, n_risers=1, pitch_diameter_ratio=2.5)
        Cd_bundle = drag_coefficient_bundle(Re=Re, n_risers=4, pitch_diameter_ratio=2.5)
        assert Cd_bundle > Cd_single

    def test_returns_positive(self):
        Cd = drag_coefficient_bundle(Re=5e4, n_risers=3, pitch_diameter_ratio=2.0)
        assert Cd > 0

    def test_invalid_n_risers_raises(self):
        with pytest.raises(ValueError):
            drag_coefficient_bundle(Re=1e4, n_risers=0, pitch_diameter_ratio=2.0)


# ---------------------------------------------------------------------------
# Strouhal vortex shedding frequency
# f_s = St * U / D
# ---------------------------------------------------------------------------

class TestStrouhalFrequency:
    def test_standard_strouhal_number(self):
        """St = 0.2, U = 1.0, D = 0.5 => f_s = 0.4 Hz."""
        f_s = strouhal_frequency(U=1.0, D=0.5, St=0.2)
        assert f_s == pytest.approx(0.4, rel=1e-6)

    def test_default_strouhal_is_02(self):
        """Default St = 0.2 for subcritical cylinders."""
        f_s = strouhal_frequency(U=2.0, D=0.25)
        assert f_s == pytest.approx(0.2 * 2.0 / 0.25, rel=1e-6)

    def test_proportional_to_velocity(self):
        f1 = strouhal_frequency(U=1.0, D=0.5)
        f2 = strouhal_frequency(U=2.0, D=0.5)
        assert f2 == pytest.approx(2.0 * f1, rel=1e-6)

    def test_inversely_proportional_to_diameter(self):
        f1 = strouhal_frequency(U=1.0, D=0.5)
        f2 = strouhal_frequency(U=1.0, D=1.0)
        assert f1 == pytest.approx(2.0 * f2, rel=1e-6)

    def test_zero_velocity_returns_zero(self):
        f_s = strouhal_frequency(U=0.0, D=0.5)
        assert f_s == pytest.approx(0.0, abs=1e-12)

    def test_invalid_diameter_raises(self):
        with pytest.raises(ValueError):
            strouhal_frequency(U=1.0, D=0.0)


# ---------------------------------------------------------------------------
# Reduced velocity
# Vr = U / (f_n * D)
# ---------------------------------------------------------------------------

class TestReducedVelocity:
    def test_basic_calculation(self):
        """U=1.0, f_n=1.0, D=0.25 => Vr=4.0."""
        Vr = reduced_velocity(U=1.0, f_n=1.0, D=0.25)
        assert Vr == pytest.approx(4.0, rel=1e-6)

    def test_lock_in_range(self):
        """VIV lock-in typically occurs at Vr in [4, 8]; check a mid-range value."""
        Vr = reduced_velocity(U=1.0, f_n=0.25, D=0.5)
        assert 4.0 < Vr < 10.0

    def test_invalid_fn_raises(self):
        with pytest.raises(ValueError):
            reduced_velocity(U=1.0, f_n=0.0, D=0.5)

    def test_invalid_diameter_raises(self):
        with pytest.raises(ValueError):
            reduced_velocity(U=1.0, f_n=1.0, D=0.0)


# ---------------------------------------------------------------------------
# VIV lock-in condition
# ---------------------------------------------------------------------------

class TestVIVLockIn:
    def test_in_lock_in_range(self):
        assert viv_lock_in(Vr=5.0) is True

    def test_below_lock_in_range(self):
        assert viv_lock_in(Vr=1.0) is False

    def test_above_lock_in_range(self):
        assert viv_lock_in(Vr=12.0) is False

    def test_boundary_low(self):
        """Vr=4 is the conventional lower boundary — in lock-in."""
        assert viv_lock_in(Vr=4.0) is True

    def test_boundary_high(self):
        """Vr=8 is the conventional upper boundary — in lock-in."""
        assert viv_lock_in(Vr=8.0) is True


# ---------------------------------------------------------------------------
# VIV amplitude response (Griffin curve / Vandiver correlation)
# A/D = f(Vr, Ks)
# ---------------------------------------------------------------------------

class TestVIVAmplitudeResponse:
    def test_no_lock_in_gives_low_amplitude(self):
        """Outside lock-in: amplitude should be negligible."""
        A_D = viv_amplitude_response(Vr=2.0, Ks=0.1)
        assert A_D < 0.05

    def test_lock_in_gives_significant_amplitude(self):
        """At Vr~5, low damping => A/D should be ~0.5-1.5 range."""
        A_D = viv_amplitude_response(Vr=5.5, Ks=0.05)
        assert 0.1 < A_D < 2.0

    def test_higher_damping_reduces_amplitude(self):
        """Higher mass-damping (Ks) suppresses VIV."""
        A_low = viv_amplitude_response(Vr=5.5, Ks=0.05)
        A_high = viv_amplitude_response(Vr=5.5, Ks=1.0)
        assert A_low > A_high

    def test_returns_non_negative(self):
        for Vr in (1.0, 5.0, 9.0):
            assert viv_amplitude_response(Vr=Vr, Ks=0.1) >= 0.0


# ---------------------------------------------------------------------------
# VIV fatigue damage  (S-N Palmgren-Miner)
# D = sum(n_i / N_i)
# N_i from the bilinear DNV-RP-C203 (October 2011) D-curve:
#   air          Table 2-1: m1 = 3, log a1 = 12.164 (N <= 1e7); m2 = 5, log a2 = 15.606
#   seawater_cp  Table 2-2: m1 = 3, log a1 = 11.764 (N <= 1e6); m2 = 5, log a2 = 15.606
# Expected values below are hand calculations from those table rows.
# ---------------------------------------------------------------------------

class TestSNDCurveCycles:
    def test_air_above_knee_uses_first_segment(self):
        # S = 100 MPa: log N = 12.164 - 3 * 2 = 6.164 -> N = 1.4588e6 (<= 1e7)
        assert sn_d_curve_cycles(100.0, "air") == pytest.approx(1.458814e6, rel=1e-6)

    def test_air_below_knee_uses_second_segment(self):
        # S = 30 MPa: first segment gives log N = 12.164 - 3 * 1.477121 = 7.7326 > 7,
        # so the second segment applies: log N = 15.606 - 5 * 1.477121 = 8.220394
        # -> N = 1.661092e8 (the single slope would give 5.403e7, 3.07 times fewer).
        assert sn_d_curve_cycles(30.0, "air") == pytest.approx(1.661092e8, rel=1e-6)

    def test_seawater_cp_above_knee_uses_first_segment(self):
        # S = 100 MPa: log N = 11.764 - 3 * 2 = 5.764 -> N = 5.807644e5 (<= 1e6)
        assert sn_d_curve_cycles(100.0, "seawater_cp") == pytest.approx(5.807644e5, rel=1e-6)

    def test_seawater_cp_below_knee_uses_second_segment(self):
        # S = 60 MPa: first segment gives log N = 11.764 - 3 * 1.778151 = 6.4295 > 6,
        # so log N = 15.606 - 5 * 1.778151 = 6.715244 -> N = 5.190913e6.
        assert sn_d_curve_cycles(60.0, "seawater_cp") == pytest.approx(5.190913e6, rel=1e-6)

    def test_knee_is_continuous_in_air(self):
        # Knee stress in air: 10 ** ((12.164 - 7) / 3) = 52.64 MPa; Table 2-1 lists the
        # fatigue limit as 52.63 MPa (log a1 is tabulated to three decimals).
        s_knee = 10 ** ((12.164 - 7.0) / 3.0)
        assert s_knee == pytest.approx(52.63, abs=0.02)
        below = sn_d_curve_cycles(s_knee * 0.9999, "air")
        above = sn_d_curve_cycles(s_knee * 1.0001, "air")
        assert below == pytest.approx(1e7, rel=1e-2)
        assert above == pytest.approx(1e7, rel=1e-2)

    def test_unknown_environment_raises(self):
        with pytest.raises(ValueError, match="environment"):
            sn_d_curve_cycles(50.0, "free_corrosion")

    def test_nonpositive_stress_raises(self):
        with pytest.raises(ValueError):
            sn_d_curve_cycles(0.0, "air")


class TestVIVFatigueDamage:
    def test_zero_cycles_zero_damage(self):
        D = viv_fatigue_damage(stress_ranges=[], cycle_counts=[], environment="air")
        assert D == pytest.approx(0.0, abs=1e-12)

    def test_environment_is_required(self):
        with pytest.raises(TypeError):
            viv_fatigue_damage(stress_ranges=[50e6], cycle_counts=[1000])

    def test_unknown_environment_raises(self):
        with pytest.raises(ValueError, match="environment"):
            viv_fatigue_damage(
                stress_ranges=[50e6], cycle_counts=[1000], environment="cp"
            )

    def test_air_block_above_knee(self):
        # 100 MPa, 1000 cycles: N = 1.458814e6 -> D = 1000 / 1.458814e6 = 6.854883e-4
        D = viv_fatigue_damage(
            stress_ranges=[100e6], cycle_counts=[1000], environment="air"
        )
        assert D == pytest.approx(6.854883e-4, rel=1e-6)

    def test_air_block_below_knee(self):
        # 30 MPa, 1e6 cycles: N = 1.661092e8 -> D = 1e6 / 1.661092e8 = 6.020136e-3
        D = viv_fatigue_damage(
            stress_ranges=[30e6], cycle_counts=[1e6], environment="air"
        )
        assert D == pytest.approx(6.020136e-3, rel=1e-6)

    def test_seawater_cp_blocks_on_each_side_of_knee(self):
        # 100 MPa x 1000: D1 = 1000 / 5.807644e5 = 1.721869e-3
        # 60 MPa x 1e5:   D2 = 1e5 / 5.190913e6 = 1.926443e-2
        D = viv_fatigue_damage(
            stress_ranges=[100e6, 60e6],
            cycle_counts=[1000, 1e5],
            environment="seawater_cp",
        )
        assert D == pytest.approx(1.721869e-3 + 1.926443e-2, rel=1e-6)

    def test_legacy_single_slope_by_name(self):
        # Pre-#272 behaviour: log N = 12.164 - 3 log10(S) at every cycle count.
        # 30 MPa: N = 5.403016e7 -> D = 1e6 / 5.403016e7 = 1.850818e-2
        D = viv_fatigue_damage(
            stress_ranges=[30e6],
            cycle_counts=[1e6],
            environment="legacy_single_slope",
        )
        assert D == pytest.approx(1.850818e-2, rel=1e-6)

    def test_more_cycles_more_damage(self):
        D1 = viv_fatigue_damage(stress_ranges=[50e6], cycle_counts=[1000], environment="air")
        D2 = viv_fatigue_damage(stress_ranges=[50e6], cycle_counts=[2000], environment="air")
        assert D2 == pytest.approx(2.0 * D1, rel=1e-6)

    def test_miner_sum_is_additive(self):
        D_combined = viv_fatigue_damage(
            stress_ranges=[50e6, 100e6],
            cycle_counts=[1000, 500],
            environment="air",
        )
        D1 = viv_fatigue_damage(stress_ranges=[50e6], cycle_counts=[1000], environment="air")
        D2 = viv_fatigue_damage(stress_ranges=[100e6], cycle_counts=[500], environment="air")
        assert D_combined == pytest.approx(D1 + D2, rel=1e-6)

    def test_mismatched_lengths_raises(self):
        with pytest.raises(ValueError):
            viv_fatigue_damage(
                stress_ranges=[50e6, 100e6], cycle_counts=[1000], environment="air"
            )


# ---------------------------------------------------------------------------
# Effective tension  (internal pressure effects — TNE012-1)
# T_eff = T_wall - pi * A_i + pe * A_e
# ---------------------------------------------------------------------------

class TestEffectiveTension:
    def test_zero_pressure_equals_wall_tension(self):
        """No internal/external pressure => T_eff = T_wall."""
        D = 0.3239
        t = 0.0143
        T_eff = effective_tension(T_wall=1e6, pi=0.0, pe=0.0, D=D, t=t)
        assert T_eff == pytest.approx(1e6, rel=1e-6)

    def test_internal_pressure_reduces_tension(self):
        """High internal pressure produces end-cap force that reduces effective tension."""
        D, t = 0.3239, 0.0143
        T_no_p = effective_tension(T_wall=2e6, pi=0.0, pe=0.0, D=D, t=t)
        T_with_p = effective_tension(T_wall=2e6, pi=20e6, pe=0.0, D=D, t=t)
        assert T_with_p < T_no_p

    def test_external_pressure_increases_tension(self):
        """External pressure on cap increases effective tension."""
        D, t = 0.3239, 0.0143
        T_no_p = effective_tension(T_wall=2e6, pi=0.0, pe=0.0, D=D, t=t)
        T_with_ext = effective_tension(T_wall=2e6, pi=0.0, pe=5e6, D=D, t=t)
        assert T_with_ext > T_no_p

    def test_known_value(self):
        """
        T_wall=5 MN, pi=10 MPa, pe=1 MPa, D=0.5 m, t=0.02 m
        r_i = D/2 - t = 0.23 m  => A_i = pi * 0.23^2 = 0.16619 m^2
        A_e = pi * (D/2)^2     = pi * 0.0625 = 0.19635 m^2
        T_eff = 5e6 - 10e6*0.16619 + 1e6*0.19635
        """
        D, t = 0.5, 0.02
        r_i = D / 2 - t
        A_i = math.pi * r_i**2
        A_e = math.pi * (D / 2)**2
        T_wall = 5e6
        pi_p = 10e6
        pe = 1e6
        expected = T_wall - pi_p * A_i + pe * A_e
        T_eff = effective_tension(T_wall=T_wall, pi=pi_p, pe=pe, D=D, t=t)
        assert T_eff == pytest.approx(expected, rel=1e-5)


# ---------------------------------------------------------------------------
# Riser natural frequency — pinned-pinned Euler-Bernoulli beam (#317)
# f_n = (pi / 2) * (n / L)**2 * sqrt(EI / m)
# ---------------------------------------------------------------------------

class TestRiserNaturalFrequency:
    def test_mode_1_positive(self):
        f = riser_natural_frequency(n=1, L=500.0, EI=1e8, m=200.0)
        assert f > 0

    def test_mode_2_is_four_times_mode_1(self):
        """Pinned-pinned beam: f_n scales with n**2 (a taut string scales with n)."""
        f1 = riser_natural_frequency(n=1, L=500.0, EI=1e8, m=200.0)
        f2 = riser_natural_frequency(n=2, L=500.0, EI=1e8, m=200.0)
        assert f2 == pytest.approx(4.0 * f1, rel=1e-12)

    def test_frequency_scales_with_inverse_length_squared(self):
        f_short = riser_natural_frequency(n=1, L=200.0, EI=1e8, m=200.0)
        f_long = riser_natural_frequency(n=1, L=500.0, EI=1e8, m=200.0)
        assert f_short / f_long == pytest.approx((500.0 / 200.0) ** 2, rel=1e-12)

    def test_stiffer_riser_higher_frequency(self):
        f_soft = riser_natural_frequency(n=1, L=500.0, EI=1e7, m=200.0)
        f_stiff = riser_natural_frequency(n=1, L=500.0, EI=1e9, m=200.0)
        assert f_stiff == pytest.approx(10.0 * f_soft, rel=1e-12)

    def test_hand_calculation(self):
        """
        n = 1, L = 100 m, EI = 1e8 N m^2, m = 200 kg/m.
        sqrt(EI / m) = sqrt(5e5) = 707.10678 m^2/s
        (n / L)^2    = 1e-4 1/m^2
        f_1 = 1.5707963 * 1e-4 * 707.10678 = 0.1110721 Hz
        (the expression before #317 gave 3.5355, in m/s)
        """
        f = riser_natural_frequency(n=1, L=100.0, EI=1e8, m=200.0)
        assert f == pytest.approx(0.1110721, rel=1e-6)

    def test_satisfies_the_beam_equation(self):
        """omega_n**2 * m == EI * (n pi / L)**4 for the pinned-pinned mode."""
        n, L, EI, m = 3, 250.0, 4.2e8, 310.0
        omega = 2.0 * math.pi * riser_natural_frequency(n=n, L=L, EI=EI, m=m)
        assert omega**2 * m == pytest.approx(EI * (n * math.pi / L) ** 4, rel=1e-12)

    def test_units_balance_to_hertz(self):
        pint = pytest.importorskip("pint")
        ureg = pint.UnitRegistry()
        L = 100.0 * ureg.m
        EI = 1e8 * ureg.N * ureg.m**2
        m = 200.0 * ureg.kg / ureg.m
        f = (math.pi / 2.0) * (1 / L) ** 2 * ((EI / m) ** 0.5)
        assert f.to(ureg.Hz).magnitude == pytest.approx(
            riser_natural_frequency(n=1, L=100.0, EI=1e8, m=200.0), rel=1e-12
        )

    def test_whole_float_mode_number_accepted(self):
        assert riser_natural_frequency(n=2.0, L=100.0, EI=1e8, m=200.0) == (
            riser_natural_frequency(n=2, L=100.0, EI=1e8, m=200.0)
        )

    def test_invalid_mode_raises(self):
        with pytest.raises(ValueError, match="Mode number n"):
            riser_natural_frequency(n=0, L=500.0, EI=1e8, m=200.0)
        with pytest.raises(ValueError, match="Mode number n"):
            riser_natural_frequency(n=1.5, L=500.0, EI=1e8, m=200.0)

    def test_invalid_length_raises(self):
        with pytest.raises(ValueError):
            riser_natural_frequency(n=1, L=0.0, EI=1e8, m=200.0)

    @pytest.mark.parametrize("field", ["L", "EI", "m"])
    @pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf"), None])
    def test_bad_input_names_the_field(self, field, bad):
        kwargs = dict(n=1, L=100.0, EI=1e8, m=200.0)
        kwargs[field] = bad
        with pytest.raises(ValueError, match=rf"^{field} must be positive and finite"):
            riser_natural_frequency(**kwargs)
