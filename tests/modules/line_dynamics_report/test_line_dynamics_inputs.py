"""A later NaN in a column must not silently leave the first row as its extreme."""

import math
from dataclasses import fields, replace

import pytest

from assetutilities.line_dynamics_report.bending_report import (
    DirectionConvention,
    DynamicsRow,
    ReportAllowables,
    ReportMetadata,
    calculate_bending_report,
    reduce_dynamics_row,
)
from assetutilities.line_dynamics_report.layback_summary import (
    LaybackSummaryInputs,
    calculate_layback_summary,
)

RAW = DynamicsRow("Hs1.00-Tp08.0", *([1.0] * 17))
META = ReportMetadata("sample_step", "", "")
LIMITS = ReportAllowables(2, 2, "1", 5)
LAYBACK = LaybackSummaryInputs(*([(1, None)] * 7))
NONFINITE = (math.nan, math.inf, -math.inf)


@pytest.mark.parametrize("name", [f.name for f in fields(RAW) if f.type is float])
@pytest.mark.parametrize("bad", NONFINITE)
def test_report_fields(name, bad):
    row = replace(RAW, **{name: bad})
    with pytest.raises(ValueError, match=name) as exc:
        calculate_bending_report((RAW, row), META, LIMITS)
    assert "finite" in str(exc.value) and str(bad) in str(exc.value)


@pytest.mark.parametrize("bad", [*NONFINITE, -1])
@pytest.mark.parametrize(
    "name",
    ["tulip_contact_load_kn", "moonpool_minimum_bend_radius_m", "layspan_minimum_bend_radius_m"],
)
def test_limits(name, bad):
    with pytest.raises(ValueError, match=name) as exc:
        calculate_bending_report((), META, replace(LIMITS, **{name: bad}))
    assert str(bad) in str(exc.value)


@pytest.mark.parametrize(
    "name",
    [
        "moonpool_minimum_bend_radius_m",
        "layspan_minimum_bend_radius_m",
        "contact_load_kn",
        "current_factor_dimensionless",
    ],
)
def test_magnitudes(name):
    with pytest.raises(ValueError, match=name):
        reduce_dynamics_row(replace(RAW, **{name: -1}))


@pytest.mark.parametrize(
    "name,bad",
    [
        ("north_offset_deg", math.nan),
        ("straight_angle_deg", -1),
        ("full_turn_deg", math.inf),
        ("full_turn_deg", -1),
    ],
)
def test_convention(name, bad):
    with pytest.raises(ValueError, match=name):
        reduce_dynamics_row(RAW, DirectionConvention(**{name: bad}))


@pytest.mark.parametrize("name", [f.name for f in fields(LAYBACK)])
@pytest.mark.parametrize("bad", NONFINITE)
def test_layback_extrema(name, bad):
    with pytest.raises(ValueError, match=name) as exc:
        calculate_layback_summary(replace(LAYBACK, **{name: (1, bad)}))
    assert "[1]" in str(exc.value) and str(bad) in str(exc.value)


@pytest.mark.parametrize("name", ["minimum_bend_radius_m", "allowable_curve_radius_m"])
def test_layback_radius(name):
    with pytest.raises(ValueError, match=name):
        calculate_layback_summary(replace(LAYBACK, **{name: (-1,)}))


def test_compression_and_blank_cells():
    report = calculate_bending_report((RAW, replace(RAW, upper_tension_min_kn=-2)), META, LIMITS)
    assert report.minima[1] == -2
    summary = calculate_layback_summary(replace(LAYBACK, bottom_tension_min_te=(None, -2, 3)))
    assert summary.bottom_tension_min_te == -2
    assert summary.exit_tension_max_te == 1
