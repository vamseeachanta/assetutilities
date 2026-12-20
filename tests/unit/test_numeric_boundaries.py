"""Checks of ranges, units and the distinction between labels and results."""

import math
from dataclasses import replace

import pytest

from assetutilities import math_helpers as mh
from assetutilities.common.validation import DataValidator
from assetutilities.constants import conversions as c, seawater
from assetutilities.line_dynamics_report import bending_report as bending
from assetutilities.line_dynamics_report.layback_summary import (
    LaybackSummaryInputs,
    calculate_layback_summary,
)
from assetutilities.units import TrackedQuantity, unit_convert_mcp
from assetutilities.units.domains import metocean
from assetutilities.units.output_formatter import UnitFormatter


@pytest.mark.parametrize(
    "fn",
    [
        c.kg_to_lb,
        c.lb_to_kg,
        c.kg_to_tonne,
        c.tonne_to_kg,
        c.tonne_to_short_ton,
        c.short_ton_to_tonne,
        c.depth_to_pressure_kpa,
        lambda x: metocean.convert_speed(x, "m/s", "knots"),
    ],
)
def test_nonnegative_conversions(fn):
    with pytest.raises(ValueError):
        fn(-1e-6)
    assert fn(0) == 0 < fn(1e-6)


@pytest.mark.parametrize(
    "unit,name,zero,conversion",
    [
        ("degC", "celsius", -273.15, c.celsius_to_kelvin),
        ("degC", "celsius", -273.15, c.celsius_to_fahrenheit),
        ("degF", "fahrenheit", -459.67, c.fahrenheit_to_celsius),
        ("K", "kelvin", 0, c.kelvin_to_celsius),
    ],
)
def test_absolute_zero(unit, name, zero, conversion):
    for fn in (
        conversion,
        lambda x: metocean.convert_temperature(x, name, "kelvin"),
        lambda x: TrackedQuantity(x, unit).to("K").magnitude,
        lambda x: unit_convert_mcp.mcp_tool(dict(value=x, from_unit=unit, to_unit="K"))[
            "result"
        ]["value"],
    ):
        with pytest.raises(ValueError):
            fn(zero - 1e-6)
        assert fn(zero) < fn(zero + 1e-6)


@pytest.mark.parametrize(
    "fn",
    [
        seawater.seawater_density,
        seawater.seawater_dynamic_viscosity,
        seawater.seawater_kinematic_viscosity,
    ],
)
def test_seawater_window(fn):
    for calculate, high in [(lambda x: fn(x, 35), 40), (lambda x: fn(15, x), 42)]:
        for x in (-1e-6, high + 1e-6):
            with pytest.raises(ValueError):
                calculate(x)
        for x in (0, 1e-6, high - 1e-6, high):
            assert calculate(x) > 0


@pytest.mark.parametrize(
    "fn",
    [mh.pipe_cross_section_area, mh.pipe_moment_of_inertia, mh.pipe_section_modulus],
)
def test_pipe_wall_must_leave_a_bore(fn):
    assert fn(2, 0.999999) > 0
    for t in (1, 1.000001):
        with pytest.raises(ValueError):
            fn(2, t)


def test_sort_and_compare_converted_quantities_before_display():
    limit = TrackedQuantity(1, "m")
    values = [TrackedQuantity(x, "cm") for x in (99.9999, 100, 100.0001)]
    assert values[0] < limit == values[1] < values[2]
    assert sorted(values[::-1]) == values
    assert len({UnitFormatter().format_quantity(q, "m") for q in values}) == 1
    assert [q > limit for q in values] == [False, False, True]


def test_workbook_labels_do_not_round_response_extrema():
    # The four-character period token is floored for the workbook column.
    # Response extrema must distinguish adjacent measurements.
    raw = bending.DynamicsRow("Hs1.00-Tp1.99", *([1.0] * 17))
    values = (math.nextafter(1, 0), 1, math.nextafter(1, 2))
    rows = tuple(
        replace(
            raw,
            case_filename="Hs1.00-Tp" + period,
            contact_load_kn=x,
            reference_current_speed_m_per_s=speed,
        )
        for period, x, speed in zip(("1.99", "2.00", "2.01"), values, (-1e-6, 0, 1e-6))
    )
    report = bending.calculate_bending_report(
        rows,
        bending.ReportMetadata("test_step", "", ""),
        bending.ReportAllowables(1, 1, "", 1),
    )
    assert [r.wave_period_s for r in report.rows] == [1, 2, 2]
    assert [r.current_direction_clockwise_from_north_deg for r in report.rows] == [
        0,
        0,
        89,
    ]
    assert (report.minima[9], report.maxima[9]) == (values[0], values[2])
    summary = calculate_layback_summary(LaybackSummaryInputs(*([values] * 7)))
    assert summary.minimum_bend_radius_m == values[0]
    assert summary.exit_tension_max_te == values[2]


def test_quality_colour_boundaries():
    colour = DataValidator()._get_quality_color
    for point, low, high in [(60, "red", "yellow"), (80, "yellow", "green")]:
        assert [colour(point + d) for d in (-0.001, 0, 0.001)] == [low, high, high]
