# ABOUTME: Bad input to the calculation functions raises ValueError naming the field (#319-#325, #327-#330).
# ABOUTME: Valid inputs return the values main returned before the checks were added.
import datetime
import math

import numpy as np
import pytest

from assetutilities.calculations import casing_pipe as cp
from assetutilities.calculations import drilling_riser as dr
from assetutilities.calculations import lifecycle_cost as lc
from assetutilities.calculations import pipeline_dnv as pd
from assetutilities.calculations import riser_array as ra
from assetutilities.calculations import riser_dynamics as rd
from assetutilities.calculations import riser_viv as rv
from assetutilities.calculations import scr_fatigue as s
from assetutilities.calculations import tlp_well_system as t
from assetutilities.calculations import wellhead_fatigue as w

NAN = float("nan")
INF = float("inf")


def _kim(**changes):
    kwargs = dict(
        fn_vacuum_hz=0.1, internal_pressure_psi=20000.0, external_pressure_psi=0.0,
        pipe_cross_section_in2=100.0, riser_length_ft=5000.0, riser_weight_lbf=1e8,
    )
    kwargs.update(changes)
    return dr.kim_natural_frequency_with_pressure(**kwargs)


def _casing(od=9.625, wall=0.472):
    return cp.CasingPipeProperties(od_in=od, wall_thickness_in=wall, yield_strength_psi=80000.0)


# (issue, call, field named in the message)
BAD = [
    # #319 NaN passed the range checks
    ("319", lambda: rv.drag_coefficient_smooth_cylinder(NAN), "Re"),
    ("319", lambda: rv.drag_coefficient_smooth_cylinder(None), "Re"),
    ("319", lambda: rv.viv_lock_in(NAN), "Vr"),
    ("319", lambda: rv.viv_lock_in(-5.0), "Vr"),
    ("319", lambda: ra.hydrodynamic_shadow_factor(NAN), "spacing_ratio"),
    ("319", lambda: ra.hydrodynamic_shadow_factor(INF), "spacing_ratio"),
    ("319", lambda: rd.smith_residual_collapse_factor(NAN), "ovality"),
    # #320 negative cycles, frequency or duration
    ("320", lambda: w.annual_fatigue_damage(-1e6, 1e7), "n_applied"),
    ("320", lambda: w.annual_fatigue_damage(NAN, 1e7), "n_applied"),
    ("320", lambda: w.annual_fatigue_damage(1e6, INF), "n_f"),
    ("320", lambda: w.accumulate_fatigue_damage([(1e6, 1e7), (-1e6, 1e7)]), r"blocks\[1\] n_applied"),
    ("320", lambda: w.fatigue_life_years(-1e7, 1e6), "n_f"),
    ("320", lambda: w.fatigue_life_years(1e7, NAN), "cycles_per_year"),
    ("320", lambda: w.viv_wellhead_fatigue_damage(1000, -0.5, 1, 1e12, 3), "viv_frequency_hz"),
    ("320", lambda: w.viv_wellhead_fatigue_damage(1000, 0.5, -1, 1e12, 3), "exposure_years"),
    ("320", lambda: t.wellhead_fatigue_accumulation([50.0], [1e6], -20, 1e12, 3), "service_years"),
    ("320", lambda: t.wellhead_fatigue_accumulation([50.0], [NAN], 20, 1e12, 3), r"annual_cycles\[0\]"),
    ("320", lambda: s.fatigue_damage_tdz([50.0], [-1e6], [20.0], 1e12, 3), r"cycle_counts\[0\]"),
    ("320", lambda: s.fatigue_damage_tdz([50.0], [1e6], [NAN], 1e12, 3), "kc"),
    # #321 pitch ratio outside the stated range
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 3, 1.0), "pitch_diameter_ratio"),
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 3, 0.5), "pitch_diameter_ratio"),
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 3, -2.0), "pitch_diameter_ratio"),
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 3, 4.5), "pitch_diameter_ratio"),
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 3, NAN), "pitch_diameter_ratio"),
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 1, 0.0), "pitch_diameter_ratio"),
    ("321", lambda: rv.drag_coefficient_bundle(1e5, 2.5, 2.0), "n_risers"),
    # #322 unsupported shape, bad KC
    ("322", lambda: rd.vandiver_added_mass_coefficient("square", 5.0), "shape"),
    ("322", lambda: rd.vandiver_added_mass_coefficient("circular", -5.0), "kc_number"),
    ("322", lambda: rd.vandiver_added_mass_coefficient("circular", NAN), "kc_number"),
    # #323 unchecked coefficients
    ("323", lambda: rd.smith_residual_collapse_factor(0.05, k=-2.0), "k"),
    ("323", lambda: rd.smith_residual_collapse_factor(0.05, k=NAN), "k"),
    ("323", lambda: ra.check_minimum_spacing(0.1, 1.0, -3.0), "min_multiplier"),
    ("323", lambda: ra.check_minimum_spacing(0.1, 1.0, NAN), "min_multiplier"),
    ("323", lambda: ra.check_minimum_spacing(NAN, 1.0), "centre_to_centre"),
    # #324 effectiveness outside [0, 1], negative damage
    ("324", lambda: dr.jacobsen_suppression_damage_ratio(0.5, 1.5), "suppression_effectiveness"),
    ("324", lambda: dr.jacobsen_suppression_damage_ratio(0.5, -1.0), "suppression_effectiveness"),
    ("324", lambda: dr.jacobsen_suppression_damage_ratio(-0.5, 0.5), "unsuppressed_damage"),
    ("324", lambda: dr.jacobsen_suppression_damage_ratio(NAN, 0.5), "unsuppressed_damage"),
    # #325 negative radicand, missing weight or length
    ("325", lambda: dr.kim_natural_frequency_with_pressure(0.1, 20000.0, 0.0, 100.0, 5000.0, 100000.0), "negative radicand"),
    ("325", lambda: _kim(riser_weight_lbf=0.0), "riser_weight_lbf"),
    ("325", lambda: _kim(riser_length_ft=0.0), "riser_length_ft"),
    ("325", lambda: _kim(riser_length_ft=NAN), "riser_length_ft"),
    ("325", lambda: _kim(fn_vacuum_hz=-0.1), "fn_vacuum_hz"),
    ("325", lambda: _kim(internal_pressure_psi=NAN), "internal_pressure_psi"),
    ("325", lambda: _kim(pipe_cross_section_in2=-1.0), "pipe_cross_section_in2"),
    # #327 baseline stiffness and slope
    ("327", lambda: w.britton_fatigue_life_multiplier(0.0, 5e5, 3), "baseline_stiffness"),
    ("327", lambda: w.britton_fatigue_life_multiplier(-1e6, 5e5, 3), "baseline_stiffness"),
    ("327", lambda: w.britton_fatigue_life_multiplier(-1e6, 5e5, 3.5), "baseline_stiffness"),
    ("327", lambda: w.britton_fatigue_life_multiplier(1e6, 5e5, -3), "m"),
    ("327", lambda: w.britton_fatigue_life_multiplier(NAN, 5e5, 3), "baseline_stiffness"),
    # #328 durations
    ("328", lambda: lc.maintenance_cost_mtbf(1e5, -2.0, 10.0), "mtbf_years"),
    ("328", lambda: lc.maintenance_cost_mtbf(1e5, 0.0, 10.0), "mtbf_years"),
    ("328", lambda: lc.maintenance_cost_mtbf(1e5, NAN, 10), "mtbf_years"),
    ("328", lambda: lc.maintenance_cost_mtbf(1e5, 2.0, -10), "years"),
    ("328", lambda: lc.maintenance_cost_mtbf(-1e5, 2.0, 10), "cost_per_event"),
    ("328", lambda: lc.effective_transit_days(-10.0, 0.2), "nominal_days"),
    ("328", lambda: lc.effective_transit_days(10.0, NAN), "downtime_fraction"),
    # #329 incidental pressure
    ("329", lambda: pd.pressure_containment_check(-30e6, 0.3239, 0.0206, 450e6, 535e6), "P_li"),
    ("329", lambda: pd.pressure_containment_check(NAN, 0.3239, 0.0206, 450e6, 535e6), "P_li"),
    ("329", lambda: pd.pressure_containment_check(INF, 0.3239, 0.0206, 450e6, 535e6), "P_li"),
    # #330 casing geometry and design pressure
    ("330", lambda: _casing(wall=6.0), "wall_thickness_in"),
    ("330", lambda: _casing(wall=9.625 / 2), "wall_thickness_in"),
    ("330", lambda: _casing(wall=-0.5), "wall_thickness_in"),
    ("330", lambda: _casing(od=NAN), "od_in"),
    ("330", lambda: _casing(od=None), "od_in"),
    ("330", lambda: cp.wall_thickness_for_design_pressure(-9.625, 5000.0, yield_strength_psi=80000.0), "od_in"),
    ("330", lambda: cp.wall_thickness_for_design_pressure(9.625, -5000.0, yield_strength_psi=80000.0), "design_pressure_psi"),
    ("330", lambda: cp.wall_thickness_for_design_pressure(9.625, 0.0, yield_strength_psi=80000.0), "design_pressure_psi"),
]


@pytest.mark.parametrize(
    ("issue", "call", "field"), BAD, ids=[f"{i}-{n}-{f}" for n, (i, _, f) in enumerate(BAD)]
)
def test_bad_input_raises_value_error_naming_the_field(issue, call, field):
    with pytest.raises(ValueError, match=field):
        call()


# Values returned by main before the checks were added; each is unchanged.
VALID = {
    'drag_coefficient_smooth_cylinder(3.5e5)': 0.75,
    'drag_coefficient_bundle(1e5, 3, 2.0)': 1.7999999999999998,
    'drag_coefficient_bundle(7e5, 4, 1.5)': 0.84,
    'drag_coefficient_bundle(1e5, 1, 1.0)': 1.2,
    'viv_lock_in(5.0)': True,
    'viv_lock_in(0.0)': False,
    'hydrodynamic_shadow_factor(3.0)': 0.6671289163019205,
    'check_minimum_spacing(3.5, 1.0)': True,
    'smith_residual_collapse_factor(0.05)': 0.9,
    'smith_residual_collapse_factor(0.05, k=0.0)': 1.0,
    'vandiver_added_mass_coefficient()': 1.0,
    "vandiver_added_mass_coefficient('circular', 5.0)": 1.0,
    'annual_fatigue_damage(1e6, 1e7)': 0.1,
    'accumulate_fatigue_damage([(1e6, 1e7), (0.0, 1e8)])': 0.1,
    'fatigue_life_years(1e7, 1e6)': 10.0,
    'viv_wellhead_fatigue_damage(1000, 0.5, 1, 1e12, 3)': 15778.8,
    'viv_wellhead_fatigue_damage(1000, 0.0, 1, 1e12, 3)': 0.0,
    'britton_fatigue_life_multiplier(1e6, 5e5, 3)': 8.0,
    'wellhead_fatigue_accumulation([50.0], [1e6], 20, 1e12, 3)': 2.5,
    'fatigue_damage_tdz([50.0], [1e6], [20.0], 1e12, 3)': 0.125,
    'fatigue_damage_tdz([50.0, 30.0], [1e6, 0.0], [5.0, 12.0], 1e12, 3)': 0.140625,
    'jacobsen_suppression_damage_ratio(0.5, 0.8)': 0.09999999999999998,
    'kim(0.1, 20000.0, 0.0, 100.0, 5000.0, 1e8)': 0.0895883871926609,
    'kim(0.5, 1000.0, 2000.0, 10.0, 5000.0, 5e5)': 0.5471270620298787,
    'maintenance_cost_mtbf(1e5, 2.0, 10.0)': 500000.0,
    'effective_transit_days(10.0, 0.2)': 12.5,
    'pressure_containment_check(30e6, 0.3239, 0.0206, 450e6, 535e6)': 0.7755672353893015,
    'pressure_containment_check(0.0, 0.3239, 0.0206, 450e6, 535e6)': 0.0,
    'axial_tensile_yield_strength(9.625, 0.472, 80000)': 1085788.7078016852,
    'burst_pressure_rating(9.625, 0.472, 80000)': 6865.454545454545,
    'wall_thickness_for_design_pressure(9.625, 5000, 80000)': 0.34375,
}

_CALLS = {
    "drag_coefficient_smooth_cylinder(3.5e5)": lambda: rv.drag_coefficient_smooth_cylinder(3.5e5),
    "drag_coefficient_bundle(1e5, 3, 2.0)": lambda: rv.drag_coefficient_bundle(1e5, 3, 2.0),
    "drag_coefficient_bundle(7e5, 4, 1.5)": lambda: rv.drag_coefficient_bundle(7e5, 4, 1.5),
    "drag_coefficient_bundle(1e5, 1, 1.0)": lambda: rv.drag_coefficient_bundle(1e5, 1, 1.0),
    "viv_lock_in(5.0)": lambda: rv.viv_lock_in(5.0),
    "viv_lock_in(0.0)": lambda: rv.viv_lock_in(0.0),
    "hydrodynamic_shadow_factor(3.0)": lambda: ra.hydrodynamic_shadow_factor(3.0),
    "check_minimum_spacing(3.5, 1.0)": lambda: ra.check_minimum_spacing(3.5, 1.0),
    "smith_residual_collapse_factor(0.05)": lambda: rd.smith_residual_collapse_factor(0.05),
    "smith_residual_collapse_factor(0.05, k=0.0)": lambda: rd.smith_residual_collapse_factor(0.05, k=0.0),
    "vandiver_added_mass_coefficient()": lambda: rd.vandiver_added_mass_coefficient(),
    "vandiver_added_mass_coefficient('circular', 5.0)": lambda: rd.vandiver_added_mass_coefficient("circular", 5.0),
    "annual_fatigue_damage(1e6, 1e7)": lambda: w.annual_fatigue_damage(1e6, 1e7),
    "accumulate_fatigue_damage([(1e6, 1e7), (0.0, 1e8)])": lambda: w.accumulate_fatigue_damage([(1e6, 1e7), (0.0, 1e8)]),
    "fatigue_life_years(1e7, 1e6)": lambda: w.fatigue_life_years(1e7, 1e6),
    "viv_wellhead_fatigue_damage(1000, 0.5, 1, 1e12, 3)": lambda: w.viv_wellhead_fatigue_damage(1000, 0.5, 1, 1e12, 3),
    "viv_wellhead_fatigue_damage(1000, 0.0, 1, 1e12, 3)": lambda: w.viv_wellhead_fatigue_damage(1000, 0.0, 1, 1e12, 3),
    "britton_fatigue_life_multiplier(1e6, 5e5, 3)": lambda: w.britton_fatigue_life_multiplier(1e6, 5e5, 3),
    "wellhead_fatigue_accumulation([50.0], [1e6], 20, 1e12, 3)": lambda: t.wellhead_fatigue_accumulation([50.0], [1e6], 20, 1e12, 3),
    "fatigue_damage_tdz([50.0], [1e6], [20.0], 1e12, 3)": lambda: s.fatigue_damage_tdz([50.0], [1e6], [20.0], 1e12, 3),
    "fatigue_damage_tdz([50.0, 30.0], [1e6, 0.0], [5.0, 12.0], 1e12, 3)": lambda: s.fatigue_damage_tdz([50.0, 30.0], [1e6, 0.0], [5.0, 12.0], 1e12, 3),
    "jacobsen_suppression_damage_ratio(0.5, 0.8)": lambda: dr.jacobsen_suppression_damage_ratio(0.5, 0.8),
    "kim(0.1, 20000.0, 0.0, 100.0, 5000.0, 1e8)": lambda: _kim(),
    "kim(0.5, 1000.0, 2000.0, 10.0, 5000.0, 5e5)": lambda: dr.kim_natural_frequency_with_pressure(0.5, 1000.0, 2000.0, 10.0, 5000.0, 5e5),
    "maintenance_cost_mtbf(1e5, 2.0, 10.0)": lambda: lc.maintenance_cost_mtbf(1e5, 2.0, 10.0),
    "effective_transit_days(10.0, 0.2)": lambda: lc.effective_transit_days(10.0, 0.2),
    "pressure_containment_check(30e6, 0.3239, 0.0206, 450e6, 535e6)": lambda: pd.pressure_containment_check(30e6, 0.3239, 0.0206, 450e6, 535e6),
    "pressure_containment_check(0.0, 0.3239, 0.0206, 450e6, 535e6)": lambda: pd.pressure_containment_check(0.0, 0.3239, 0.0206, 450e6, 535e6),
    "axial_tensile_yield_strength(9.625, 0.472, 80000)": lambda: cp.axial_tensile_yield_strength(_casing()),
    "burst_pressure_rating(9.625, 0.472, 80000)": lambda: cp.burst_pressure_rating(_casing()),
    "wall_thickness_for_design_pressure(9.625, 5000, 80000)": lambda: cp.wall_thickness_for_design_pressure(9.625, 5000.0, yield_strength_psi=80000.0),
}


@pytest.mark.parametrize("name", sorted(VALID))
def test_valid_result_unchanged(name):
    result = _CALLS[name]()
    expected = VALID[name]
    if isinstance(expected, bool):
        assert result is expected
    else:
        assert result == pytest.approx(expected, rel=1e-15, abs=0.0)


@pytest.mark.parametrize("field", [
    "fn_vacuum_hz", "internal_pressure_psi", "external_pressure_psi",
    "pipe_cross_section_in2", "riser_length_ft", "riser_weight_lbf",
])
def test_legacy_pressure_requires_real_scalars(field):
    for value in (
        True, np.bool_(True), np.ma.masked, np.ma.array(1, mask=True), NAN, INF,
        None, 1 + 0j, np.complex128(1), "invalid", datetime.datetime(2028, 2, 29),
        datetime.timedelta(days=1), np.datetime64("2028-02-29"),
        np.timedelta64(1, "ns"), np.timedelta64(1, "D"),
    ):
        with pytest.raises(ValueError, match=field):
            _kim(**{field: value})


def test_legacy_pressure_int32_product_does_not_wrap():
    # 50,000 psi * 50,000 in² = 2,500,000,000 lbf exceeds signed int32.
    result = dr.kim_natural_frequency_with_pressure(
        np.int32(1), np.int32(0), np.int32(50_000), np.int32(50_000),
        np.int32(5000), np.int32(500_000),
    )
    assert result == pytest.approx(math.sqrt(1 + 5000 * math.pi**2))


def test_kim_at_exact_cancellation_returns_zero():
    # 1 + (0 - p) * A / (W / pi^2) = 0 exactly when p * A = W / pi^2
    weight = 1e6
    area = 10.0
    pressure = weight / math.pi**2 / area
    assert _kim(internal_pressure_psi=pressure, pipe_cross_section_in2=area,
                riser_weight_lbf=weight) == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("value, low, high", [(1.2, 0, NAN), (-3, NAN, 1)])
def test_range_requires_finite_bounds(value, low, high):
    from assetutilities.calculations._checks import require_in_range

    with pytest.raises(ValueError, match="^utilization"):
        require_in_range("utilization", value, low, high)
