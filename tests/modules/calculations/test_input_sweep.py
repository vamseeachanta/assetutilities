"""Regression cases for #340. The exploratory audit is not part of these tests."""

import inspect
import math

import pytest

from assetutilities.calculations import casing_pipe as casing
from assetutilities.calculations import drilling_riser as drill
from assetutilities.calculations import lifecycle_cost as cost
from assetutilities.calculations import pipeline_dnv as pipeline
from assetutilities.calculations import riser_array
from assetutilities.calculations import riser_dynamics as dynamics
from assetutilities.calculations import riser_viv as viv
from assetutilities.calculations import scr_fatigue as scr
from assetutilities.calculations import tlp_well_system as tlp
from assetutilities.calculations import wellhead_fatigue as well

NONFINITE = (math.nan, math.inf, -math.inf)


def refuses(fn, args, field, bad):
    with pytest.raises(ValueError) as exc:
        fn(*args)
    message = str(exc.value)
    assert field in message and str(bad) in message
    assert any(word in message for word in ("must", "finite", "positive", "at least"))


# The third column names signed inputs. All other arguments here are magnitudes.
CASES = [
    (casing.temperature_derating_factor, (70,), "temperature_f"),
    (drill.gardner_bottom_tension, (8, 3, 2, 1), ""),
    (drill.dsouza_flex_riser_effective_weight, (8, 3), ""),
    (drill.grant_faired_drag_coefficient, (1, 0.7), ""),
    (drill.vandiver_lock_in_velocity, (1, 2, 0.2), ""),
    (drill.miller_mud_column_pressure, (10, 20), ""),
    (drill.imas_scr_response_amplification, (1, 2, 1), "B"),
    (
        drill.berner_riser_effective_tension,
        (10, 2, 3, 1),
        "submerged_weight_lbf_per_ft vessel_offset_tension_delta_lbf",
    ),
    (cost.marine_transport_cost, (1, 2, 3, 4), ""),
    (cost.total_installed_cost, (1, 2, 3, 4, 5), ""),
    (pipeline.local_buckling_combined_loading, (1, 0.1, 100, 1, 1, 1), "M S delta_p"),
    (pipeline.von_mises_equivalent_stress, (3, 2, 1), "sigma_l sigma_h tau"),
    (riser_array.equivalent_diameter, (2, 1), ""),
    (riser_array.de_equivalencing_factor, (2,), ""),
    (dynamics.hydrodynamic_damping_ratio, (1, 1000, 1, 2, 100, 1), ""),
    (dynamics.viv_fatigue_correction_factor, (1, 2), ""),
    (dynamics.norton_drag_coefficient, (100,), ""),
    (viv.strouhal_frequency, (1, 1, 0.2), ""),
    (viv.reduced_velocity, (1, 2, 1), ""),
    (viv.viv_amplitude_response, (2, 1), ""),
    (viv.effective_tension, (10, 2, 1, 1, 0.1), "T_wall"),
    (scr.keulegan_carpenter_number, (1, 2, 3), ""),
    (scr.allen_viv_amplitude_ratio, (6,), ""),
    (scr.brooks_viv_screening, (6,), ""),
    (scr.scr_sn_fatigue_life, (1, 100, 2), ""),
    (tlp.tendon_effective_tension, (5, -3), "delta_t_hull"),
    (tlp.riser_tensioner_stroke, (5, 1, 1), "delta_vert delta_horiz"),
    (tlp.riser_interference_check, (1, 1, 1, 0), ""),
    (tlp.critical_damping_ratio, (1, 2, 3), ""),
    (tlp.platform_set_down, (5, 3), "delta_horiz"),
    (well.sn_cycles_to_failure, (1, 100, 2), ""),
    (well.sweeney_effective_stress, (1, 2), "sigma_hoop sigma_axial"),
    (well.viv_wellhead_fatigue_damage, (1, 2, 0, 100, 2), ""),
    (well.denison_conductor_tensioner_load, (10, 2, 3), ""),
]


def invalid_scalars():
    for fn, args, signed in CASES:
        for i, name in enumerate(list(inspect.signature(fn).parameters)[: len(args)]):
            for bad in NONFINITE if name in signed.split() else (*NONFINITE, -1):
                values = (*args[:i], bad, *args[i + 1 :])
                yield pytest.param(fn, values, name, bad, id=f"{fn.__name__}-{name}-{bad}")


@pytest.mark.parametrize("fn,args,name,bad", invalid_scalars())
def test_invalid_scalars(fn, args, name, bad):
    refuses(fn, args, name, bad)


@pytest.mark.parametrize("bad", [*NONFINITE, -1])
def test_empty_fatigue_history_still_needs_valid_curve(bad):
    for fn, history in [
        (scr.fatigue_damage_tdz, ([], [], [])),
        (tlp.wellhead_fatigue_accumulation, ([], [], 1)),
    ]:
        refuses(fn, (*history, bad, 2), "a_param", bad)
        refuses(fn, (*history, 100, bad), "m_param", bad)


@pytest.mark.parametrize("bad", NONFINITE)
def test_streams_and_shortcuts(bad):
    refuses(drill.gardner_top_tension, (bad, [1]), "bottom_tension_lbf", bad)
    refuses(drill.gardner_top_tension, (1, [1, bad]), "segment_weights_lbf[1]", bad)
    refuses(cost.net_present_value, ([2, bad], 0), "costs[1]", bad)
    refuses(cost.levelized_cost, ([2, 3], [1, bad], 0), "outputs[1]", bad)
    refuses(viv.sn_d_curve_cycles, (bad, "air"), "stress_range_MPa", bad)
    for key in ("stress_ranges", "cycle_counts"):
        args = {"stress_ranges": [0], "cycle_counts": [0]}
        args[key] = [bad]
        with pytest.raises(ValueError) as exc:
            viv.viv_fatigue_damage(**args, environment="air")
        assert f"{key}[0]" in str(exc.value) and str(bad) in str(exc.value)


@pytest.mark.parametrize("bad", [*NONFINITE, -500])
def test_temperature_limits(bad):
    pipe = casing.CasingPipeProperties(10, 0.5, yield_strength_psi=80000)
    refuses(casing.rate_casing_pipe, (pipe, bad), "temperature_f", bad)
    refuses(casing.temperature_derating_factor, (bad,), "temperature_f", bad)


@pytest.mark.parametrize(
    "fn",
    [
        casing.burst_pressure_rating,
        casing.axial_tensile_yield_strength,
        casing.collapse_regime,
        casing.collapse_pressure_rating,
        casing.rate_casing_pipe,
    ],
)
@pytest.mark.parametrize("field", ["od_in", "wall_thickness_in", "yield_strength_psi"])
@pytest.mark.parametrize("bad", [*NONFINITE, -1])
def test_casing_changed_after_construction(fn, field, bad):
    pipe = casing.CasingPipeProperties(10, 0.5, yield_strength_psi=80000)
    setattr(pipe, field, bad)
    refuses(fn, (pipe,), field, bad)


def test_cost_basis():
    refuses(cost.annual_equivalent_cost, (100, 0, math.inf), "life_years", math.inf)
    refuses(cost.levelized_cost, ([10, 5], [4, -1], 0), "outputs[1]", -1)
    # Receipt of 5 leaves 10 to spread over two units of production.
    assert cost.levelized_cost([15, -5], [0, 2], 0) == 5
    assert cost.annual_equivalent_cost(100, 0, 4) == 25
    assert cost.marine_transport_cost(1, 2, 3, 4) == 11
    assert cost.total_installed_cost(1, 2, 3, 4, 5) == 15


def test_contact_and_signed_quantities():
    # Two radii of 0.5 leave no clearance at unit spacing.
    assert tlp.riser_interference_check(1, 1, 1) == (False, 0)
    # 3-4-5 triangle, either direction of motion.
    assert tlp.platform_set_down(5, -3) == pytest.approx(1)
    assert tlp.tendon_effective_tension(5, -3) == 8
    assert drill.gardner_bottom_tension(8, 3, 2, 12) == -2
    assert drill.gardner_top_tension(-2, [5, -1]) == 2
    assert drill.berner_riser_effective_tension(5, -1, 2, -3) == 4
    assert casing.temperature_derating_factor(-40) == 1
    assert pipeline.von_mises_equivalent_stress(-3, -3, 0) == 3
    assert well.sweeney_effective_stress(-3, -3) == 3
    assert viv.effective_tension(-3, 0, 0, 1, 0.1) == -3
    assert well.viv_wellhead_fatigue_damage(1, 2, 0, 100, 2) == 0


@pytest.mark.parametrize("bad", NONFINITE)
def test_curve_fields_and_bins_are_identifiable(bad):
    refuses(scr.fatigue_damage_tdz, ([1, bad], [1, 1], [1, 1], 100, 2), "stress_ranges[1]", bad)
    refuses(scr.fatigue_damage_tdz, ([1], [1], [bad], 100, 2), "kc_numbers[0]", bad)
    refuses(tlp.wellhead_fatigue_accumulation, ([bad], [1], 1, 100, 2), "stress_ranges[0]", bad)


def test_geometry_and_power_law_domain():
    refuses(tlp.platform_set_down, (5, -6), "delta_horiz", -6)
    refuses(viv.effective_tension, (1, 0, 0, 1, 0.6), "t", 0.6)
    refuses(drill.imas_scr_response_amplification, (0, 1, -2), "B", -2)
    assert drill.imas_scr_response_amplification(2, 4, -2) == 1
