"""Hand calculations at the decision boundaries in #341."""

import math

import pytest

from assetutilities.calculations import casing_pipe as casing
from assetutilities.calculations import drilling_riser_integrity as integrity
from assetutilities.calculations import pipeline_dnv as pipeline
from assetutilities.calculations import riser_array, riser_dynamics
from assetutilities.calculations import riser_viv as viv
from assetutilities.calculations import scr_fatigue as scr
from assetutilities.calculations import tlp_well_system as tlp
from assetutilities.calculations import wellhead_fatigue as well
from assetutilities.calculations.sn_curve import SNCurve, sn_cycles_to_failure


def adjacent(x):
    return math.nextafter(x, -math.inf), x, math.nextafter(x, math.inf)


@pytest.mark.parametrize("diameter,minimum", [(0.3, 0.9), (0.7, 2.1), (300, 900)])
def test_three_diameters_is_not_clear(diameter, minimum):
    # Strictly more than 3D. Changing the length scale preserves contact.
    assert [
        riser_array.check_minimum_spacing(x, diameter) for x in adjacent(minimum)
    ] == [False, False, True]


@pytest.mark.parametrize("d1,d2", [(0.2, 0.4), (0.4, 0.2)])
def test_gap_at_minimum_in_either_order(d1, d2):
    # 0.4 - (0.1 + 0.2) = 0.1 m, exactly the required gap.
    below, at, above = [
        tlp.riser_interference_check(d1, d2, x, 0.1) for x in adjacent(0.4)
    ]
    assert at == (False, 0.1)
    assert not below[0] and below[1] < 0.1
    assert above[0] and above[1] > 0.1


@pytest.mark.parametrize(
    "speed,edge,flags",
    [
        (0.04, 4, [False, True, True]),
        (0.08, 8, [True, True, False]),
    ],
)
def test_decimal_frequency_and_diameter_at_lock_in(speed, edge, flags):
    # fD = 0.01 m/s. Both ends are included, even when 0.1*0.1 rounds up.
    velocities = [viv.reduced_velocity(u, 0.1, 0.1) for u in adjacent(speed)]
    assert velocities[0] < edge == velocities[1] < velocities[2]
    assert [viv.viv_lock_in(v) for v in velocities] == flags
    assert [viv.viv_amplitude_response(v, 0) > 0 for v in velocities] == flags


@pytest.mark.parametrize(
    "environment,log_a1,log_knee",
    [
        ("air", 12.164, 7),
        ("seawater_cp", 11.764, 6),
    ],
)
def test_rounded_intercepts_cannot_extend_life_at_knee(environment, log_a1, log_knee):
    # At log S = (log a1 - log Nk)/3 the second segment gives
    # log N = log Nk - 2/3000 in both rows. Use the shorter life at the join.
    knee = 10 ** ((log_a1 - log_knee) / 3)
    shorter = 10 ** (log_knee - 2 / 3000)
    stresses = [knee * f for f in (0.999999, 1, 1.000001)]
    lives = [viv.sn_d_curve_cycles(s, environment) for s in stresses]
    assert lives[0] >= lives[1] >= lives[2]
    assert lives[1] == pytest.approx(shorter, rel=1e-12)
    assert lives[0] == pytest.approx(shorter / 0.999999**5, rel=1e-12)
    damage = [
        viv.viv_fatigue_damage([s * 1e6], [10**log_knee], environment=environment)
        for s in stresses
    ]
    assert 1 < damage[0] <= damage[1] <= damage[2]


def test_synthetic_knee():
    # At S=2, 80/S^3 gives 10 but 288/S^5 gives 9. Increasing S cannot
    # recover the lost cycle. At S=4 the first slope gives 1.25 cycles.
    curve = SNCurve(80, 3, 288, 5, 10)
    assert sn_cycles_to_failure(1, curve) == 288
    assert sn_cycles_to_failure(2, curve) == 9
    assert sn_cycles_to_failure(4, curve) == 1.25


@pytest.mark.parametrize("kind", ["sea", "tdz", "tlp", "well", "viv"])
def test_small_damage_blocks_count_in_any_order(kind):
    # One full life plus four quarter-ulp blocks is 1 + 2^-52.
    # For VIV choose 1 MPa, so N = a, and scale every count by a.
    def damage(counts):
        if kind == "sea":
            return integrity.annual_fatigue_damage(
                [dict(n_cycles=n, N_f=1) for n in counts]
            )
        if kind == "tdz":
            return scr.fatigue_damage_tdz([1] * 5, counts, [10] * 5, 1, 3)
        if kind == "tlp":
            return tlp.wellhead_fatigue_accumulation([1] * 5, counts, 1, 1, 3)
        if kind == "well":
            return well.accumulate_fatigue_damage([(n, 1) for n in counts])
        return viv.viv_fatigue_damage(
            [1e6] * 5,
            [n * 10**12.164 for n in counts],
            environment="legacy_single_slope",
        )

    counts = [1.0] + [2**-54] * 4
    assert damage(counts) == damage(counts[::-1]) == 1 + 2**-52


def test_external_pressure_cannot_cancel_overload():
    # D=1, t=1/4, fy=4 and unit factors give Sc=pi, pc=2.
    # A 1.1 Sc load cannot be cleared by subtracting half a pressure capacity.
    def check(dp):
        return pipeline.local_buckling_combined_loading(
            1, 0.25, 4, 0, 1.1 * math.pi, dp, 1, 1
        )

    for dp in (-1, -1e-8):
        with pytest.raises(ValueError, match="delta_p"):
            check(dp)
    assert check(0) == pytest.approx(1.1)
    assert check(1e-8) > check(0)


def test_shallow_catenary_does_not_lose_the_denominator():
    # For theta=1e-9 rad the relative error in 1-cos(theta) ~ theta²/2
    # is below 1e-18. Unit weight and depth give 2e18 N.
    assert riser_dynamics.tow_out_catenary_tension(
        1, 1, math.degrees(1e-9)
    ) == pytest.approx(2e18, rel=1e-14)


def test_set_down_for_a_small_offset():
    # sqrt(1 +/- x²) = 1 +/- x²/2 to within x^4 for x=1e-9.
    assert tlp.platform_set_down(1, 1e-9) == pytest.approx(5e-19, abs=1e-32)


def test_collapse_only_in_verified_strength_span():
    # Use the same bounds as casing_pipe_mcp and the catalogue comparisons
    # in test_casing_pipe_api_ratings. The cubic fit reverses outside them.
    low, high = 40000, 125000
    for yp in [adjacent(low)[0], adjacent(high)[2], 400000]:
        with pytest.raises(ValueError, match="yield_strength_psi"):
            casing.collapse_factors(yp)
    for yp in [low, adjacent(low)[2], adjacent(high)[0], high]:
        pipe = casing.CasingPipeProperties(10, 1, yield_strength_psi=yp)
        # D/t=10 is in yield collapse, P=2*Yp*(10-1)/100.
        assert casing.collapse_pressure_rating(pipe) == pytest.approx(0.18 * yp)


def test_temperature_points_and_upper_bound():
    # The documented reduction is 0.03 per 100 degrees above 200 F.
    derate = casing.temperature_derating_factor
    for temp, expected in [(200, 1), (300, 0.97), (400, 0.94)]:
        assert derate(temp - 0.01) == pytest.approx(
            min(1, expected + 0.000003), rel=1e-12
        )
        assert derate(temp) == pytest.approx(expected)
        if temp < 400:
            assert derate(temp + 0.01) == pytest.approx(expected - 0.000003, rel=1e-12)
    with pytest.raises(ValueError, match="temperature_f"):
        derate(adjacent(400)[2])


def test_larger_second_intercept_does_not_jump_at_knee():
    # N1=80/S^3 and N2=352/S^5 would give 10 and 11 at S=2.
    # Anchor the second slope at 10 so halving the stress gives 10*32.
    curve = SNCurve(80, 3, 352, 5, 10)
    assert sn_cycles_to_failure(1, curve) == pytest.approx(320)
    assert sn_cycles_to_failure(2, curve) == 10


def test_stroke_for_a_small_offset():
    # sqrt(1 + x²) - 1 is x²/2 to within x^4.
    assert tlp.riser_tensioner_stroke(1, 0, 1e-9) == pytest.approx(5e-19, abs=1e-32)


@pytest.mark.parametrize(
    "check",
    [
        # Tensile resistance = 0.1 * 0.1 = 0.01.
        lambda x: integrity.tensile_utilization(x, 0.1, 0.1),
        # Half of 0.02 plus half of the bending capacity gives unity.
        lambda x: integrity.combined_loading_utilization(x, 0.02, 1, 2),
        # In both screens D=2, t=0.1 and fy=0.1 give pc=0.01 at unit factors.
        lambda x: pipeline.pressure_containment_check(x, 2, 0.1, 0.1, 1, 1, 1, 1, 1),
        lambda x: pipeline.local_buckling_combined_loading(2, 0.1, 0.1, 0, 0, x, 1, 1),
    ],
)
def test_overload_does_not_round_back_to_unity(check):
    below, at, above = map(check, adjacent(0.01))
    assert below < 1 == at < above


def test_gap_display_stays_on_same_side_as_verdict():
    # 1.1 minus two half-diameters of 0.05 gives a 1 m gap.
    small, nominal, large = adjacent(0.1)
    clear, gap = tlp.riser_interference_check(small, small, 1.1, 1)
    assert clear and gap > 1
    assert tlp.riser_interference_check(nominal, nominal, 1.1, 1) == (False, 1)
    clear, gap = tlp.riser_interference_check(large, large, 1.1, 1)
    assert not clear and gap < 1


def test_reduced_velocity_just_above_screen_boundary():
    # 0.12 / (0.1 * 0.3) = 4. The next speed must pass Brooks' strict > 4.
    for edge, speed in [(4, 0.12), (8, 0.24)]:
        below, at, above = [viv.reduced_velocity(u, 0.1, 0.3) for u in adjacent(speed)]
        assert below < edge == at < above


def test_damage_just_above_one_remains_visible():
    # The extra 2^-54 life is smaller than half the spacing between floats.
    assert well.accumulate_fatigue_damage([(1, 1), (1, 2**54)]) > 1.0
