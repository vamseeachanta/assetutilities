"""Three-point checks of formula joins, directions and units for #341."""

import math

import pytest

from assetutilities.calculations import casing_pipe as casing
from assetutilities.calculations import drilling_riser as drill
from assetutilities.calculations import drilling_riser_integrity as integrity
from assetutilities.calculations import lifecycle_cost as cost
from assetutilities.calculations import pipeline_dnv as pipeline
from assetutilities.calculations import riser_array as array
from assetutilities.calculations import riser_dynamics as dynamics
from assetutilities.calculations import riser_viv as viv
from assetutilities.calculations import scr_fatigue as scr
from assetutilities.calculations import tlp_well_system as tlp
from assetutilities.calculations import wellhead_fatigue as well
from assetutilities.constants.conversions import lbf_to_n, psi_to_mpa


def around(x, step=1e-6):
    return x - step, x, x + step


@pytest.mark.parametrize("strength", [40000, 80000, 125000])
def test_collapse_joins(strength):
    # Unit wall gives D/t = D exactly. Adjacent formulae meet at the
    # boundaries independently checked in test_casing_pipe_collapse_regimes.
    k = casing.collapse_factors(strength)
    joins = [k.dt_yield_plastic, k.dt_plastic_transitional, k.dt_transitional_elastic]
    for point, left, right in zip(
        joins, casing.COLLAPSE_REGIMES, casing.COLLAPSE_REGIMES[1:]
    ):
        pipes = [
            casing.CasingPipeProperties(x, 1, yield_strength_psi=strength)
            for x in around(point)
        ]
        assert list(map(casing.collapse_regime, pipes)) == [left, left, right]
        thick, at, thin = map(casing.collapse_pressure_rating, pipes)
        assert thick > at > thin
        assert thick == pytest.approx(thin, rel=1e-6)


def test_pressure_wall_and_strength_directions():
    # D=10, t=0.5, Yp=80000. Barlow burst = 7,000 psi.
    for pressure, expected in zip(around(7000, 1.4), [0.4999, 0.5, 0.5001]):
        assert casing.wall_thickness_for_design_pressure(
            10, pressure, yield_strength_psi=80000
        ) == pytest.approx(expected)
    for points in [
        [(t, 80000) for t in around(0.5)],
        [(0.5, y) for y in around(80000, 1)],
    ]:
        ratings = [
            casing.rate_casing_pipe(
                casing.CasingPipeProperties(10, t, yield_strength_psi=y)
            )
            for t, y in points
        ]
        assert ratings[1].burst_psi == 7000
        for key in ("burst_psi", "collapse_psi", "tensile_yield_lbf"):
            low, at, high = (getattr(r, key) for r in ratings)
            assert low < at < high
    # The lower strength controls at fu/1.15 = 100. 2t/D = 0.1.
    values = [
        pipeline.burst_pressure_capacity(2, 0.1, fy, 115, 1, 1)
        for fy in around(100, 0.01)
    ]
    assert values == pytest.approx([9.999, 10, 10])
    for capacity in (pipeline.buckle_arrest_capacity, pipeline.burst_pressure_capacity):
        args = [200] if capacity is pipeline.burst_pressure_capacity else []
        values = [capacity(2, t, 100, *args) for t in around(0.1)]
        assert values[0] < values[1] < values[2]


def test_same_joint_and_fatigue_curve_in_two_unit_systems():
    # One square inch at 100 psi yields at 100 lbf. One inch is 0.0254 m.
    for load in around(100, 0.001):
        imperial = integrity.tensile_utilization(load, 1, 100)
        metric = integrity.tensile_utilization(
            lbf_to_n(load), 0.0254**2, psi_to_mpa(100) * 1e6
        )
        assert metric == pytest.approx(imperial, rel=1e-14)
        assert imperial == pytest.approx(load / 100)
    # For m=2, 1 MPa = 10^6 Pa scales the intercept by 10^12.
    for stress in around(2):
        life = well.sn_cycles_to_failure(stress, 400, 2)
        assert life == pytest.approx(scr.scr_sn_fatigue_life(stress * 5e5, 4e14, 2))
    assert [well.sn_cycles_to_failure(s, 400, 2) for s in (1, 2, 4)] == [400, 100, 25]


@pytest.mark.parametrize(
    "fn,points",
    [
        (dynamics.norton_drag_coefficient, [(2e5, 1.2), (5e5, 0.5)]),
        (viv.drag_coefficient_smooth_cylinder, [(2e5, 1.2), (5e5, 0.3), (1e6, 0.6)]),
        (scr.allen_viv_amplitude_ratio, [(4, 0), (8, 0.8)]),
        (scr.soil_interaction_fatigue_factor, [(10, 1)]),
        (array.hydrodynamic_shadow_factor, [(1, 0)]),
        (dynamics.smith_residual_collapse_factor, [(0.5, 0)]),
        (lambda x: dynamics.viv_fatigue_correction_factor(x, 1), [(1, 1)]),
    ],
)
def test_continuous_joins(fn, points):
    for point, expected in points:
        for x in around(point, point * 1e-9):
            assert fn(x) == pytest.approx(expected, abs=3e-9)


def test_discrete_screens_and_counts():
    assert [scr.brooks_viv_screening(v) for v in around(4)] == [
        (False, 0),
        (False, 0),
        (True, 0.9),
    ]
    assert [array.equivalent_diameter(n, 1) for n in [1, 2, 3]] == [
        1,
        math.sqrt(2),
        math.sqrt(3),
    ]
    for n in around(2):
        if n == 2:
            assert viv.riser_natural_frequency(n, 1, 1, 1) == pytest.approx(2 * math.pi)
            assert viv.drag_coefficient_bundle(1e5, n, 2) == pytest.approx(1.5)
        else:
            with pytest.raises(ValueError):
                viv.riser_natural_frequency(n, 1, 1, 1)
            with pytest.raises(ValueError):
                viv.drag_coefficient_bundle(1e5, n, 2)


@pytest.mark.parametrize(
    "fn,point,accepted",
    [
        (lambda x: viv.drag_coefficient_bundle(1e5, 2, x), 1.5, (False, True, True)),
        (lambda x: viv.drag_coefficient_bundle(1e5, 2, x), 4, (True, True, False)),
        (lambda x: drill.grant_faired_drag_coefficient(1, x), 1, (True, True, False)),
        (
            lambda x: drill.jacobsen_suppression_damage_ratio(1, x),
            1,
            (True, True, False),
        ),
        (
            lambda x: drill.imas_scr_response_amplification(x, 1, -1),
            0,
            (False, False, True),
        ),
        (
            lambda x: integrity.riser_collapse_pressure(1, 0.1, 1, x),
            0.5,
            (True, True, False),
        ),
        (
            lambda x: integrity.riser_collapse_pressure(1, x, 1, 0.3),
            0.5,
            (True, False, False),
        ),
        (lambda x: integrity.minimum_top_tension(1, 1, 1, x), 1, (False, True, True)),
        (lambda x: viv.effective_tension(1, 1, 1, 1, x), 0.5, (True, False, False)),
        (
            lambda x: casing.CasingPipeProperties(1, x, yield_strength_psi=80000).id_in,
            0.5,
            (True, False, False),
        ),
        (lambda x: dynamics.tow_out_catenary_tension(1, 1, x), 90, (True, True, False)),
        (lambda x: tlp.tendon_effective_tension(1, x), 1, (True, False, False)),
        (lambda x: tlp.platform_set_down(1, x), 1, (True, False, False)),
        (lambda x: tlp.platform_set_down(1, x), -1, (False, False, True)),
        (lambda x: cost.net_present_value([1], x), -1, (False, False, True)),
        (lambda x: cost.effective_transit_days(1, x), 1, (True, False, False)),
        (lambda x: cost.levelized_cost([1], [x], 0), 0, (False, False, True)),
    ],
)
def test_limits(fn, point, accepted):
    for x, valid in zip(around(point), accepted):
        if valid:
            assert math.isfinite(fn(x))
        else:
            with pytest.raises(ValueError):
                fn(x)


def test_zero_rate_and_zero_exposure():
    # With one year, annual cost = NPV*(1+r), including at r=0.
    for r in around(0):
        assert cost.annual_equivalent_cost(100, r, 1) == pytest.approx(
            100 * (1 + r), rel=1e-14
        )
    for x in around(0):
        for damage in (
            lambda n: viv.viv_fatigue_damage([1e6], [n], environment="air"),
            lambda n: well.viv_wellhead_fatigue_damage(1, 1, n, 1, 1),
        ):
            if x < 0:
                with pytest.raises(ValueError):
                    damage(x)
            else:
                assert (damage(x) > 0) == (x > 0)


@pytest.mark.parametrize(
    "fn,scale",
    [
        # Unit dimensions and multipliers leave the input itself except for
        # the mud pressure factor and the two damping denominators.
        (lambda x: drill.gardner_bottom_tension(x, 0, 1, 0), 1),
        (lambda x: drill.dsouza_flex_riser_effective_weight(x, 0), 1),
        (lambda x: drill.miller_mud_column_pressure(1, x), 0.052),
        (lambda x: drill.berner_riser_effective_tension(x, 0, 1), 1),
        (lambda x: integrity.riser_effective_tension(x, 0, 1), 1),
        (lambda x: integrity.bending_moment_from_offset(x, 1), 1),
        (lambda x: integrity.annual_fatigue_damage([dict(n_cycles=x, N_f=1)]), 1),
        (lambda x: cost.maintenance_cost_mtbf(x, 1, 1), 1),
        (lambda x: cost.marine_transport_cost(0, 1, x, 0), 1),
        (lambda x: cost.total_installed_cost(0, x, 0, 0, 0), 1),
        (
            lambda x: dynamics.hydrodynamic_damping_ratio(1, 1, 1, x, 1, 1),
            1 / (4 * math.pi),
        ),
        (lambda x: viv.strouhal_frequency(x, 1, 1), 1),
        (lambda x: scr.keulegan_carpenter_number(x, 1, 1), 1),
        (lambda x: scr.fatigue_damage_tdz([1], [x], [10], 1, 1), 1),
        (lambda x: tlp.wellhead_fatigue_accumulation([1], [x], 1, 1, 1), 1),
        (lambda x: tlp.critical_damping_ratio(x, 1, 1), 0.5),
        (lambda x: well.denison_conductor_tensioner_load(0, 1, x), 1),
        (lambda x: well.annual_fatigue_damage(x, 1), 1),
    ],
)
def test_nonnegative_load_or_exposure(fn, scale):
    with pytest.raises(ValueError):
        fn(-1e-6)
    assert fn(0) == 0
    assert fn(1e-6) == pytest.approx(1e-6 * scale, rel=1e-13)


@pytest.mark.parametrize(
    "fn",
    [
        lambda x: drill.vandiver_lock_in_velocity(x, 1, 1),
        lambda x: array.de_equivalencing_factor(x),
        lambda x: well.fatigue_life_years(1, x),
        lambda x: well.britton_fatigue_life_multiplier(1, x, 1),
        lambda x: well.sn_cycles_to_failure(x, 1, 1),
        lambda x: scr.scr_sn_fatigue_life(x, 1, 1),
    ],
)
def test_positive_input(fn):
    for x in (-1, 0):
        with pytest.raises(ValueError):
            fn(x)
    assert fn(1) > 0


def test_signed_and_optional_inputs():
    for x in around(0):
        assert drill.gardner_top_tension(0, [x]) == x
    with pytest.raises(ValueError):
        dynamics.vandiver_added_mass_coefficient(kc_number=-1e-6)
    for kc in [0, 1e-6]:
        assert dynamics.vandiver_added_mass_coefficient(kc_number=kc) == 1
