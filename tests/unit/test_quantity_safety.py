"""Regression cases for engineering unit conversions, operations and audit records.

Scale factors use NIST SP 811 (2008), Table 5 and Appendix B, and the gas
multiples in units.registry (EIA Monthly Energy Review, Table A4).
Temperature anchors: https://www.nist.gov/pml/owm/si-units-temperature
"""

import csv
import io
import json
import operator
from datetime import datetime, timedelta

import numpy as np
import pytest

from assetutilities.units import (
    CalculationAuditLog,
    TrackedQuantity,
    UnitSystemPolicy,
    get_registry,
)
from assetutilities.units.domains.energy import convert_energy_units
from assetutilities.units.domains.metocean import convert_pressure, convert_speed
from assetutilities.units.input_parser import parse_config_section, parse_config_value
from assetutilities.units.output_formatter import UnitFormatter


def test_small_gas_factor():
    assert convert_energy_units(np.float16(1000), "MCF", "TCF") == pytest.approx(1e-6)


def test_pressure_scale():
    assert convert_pressure(np.float16(1013), "hPa", "Pa") == 101300


@pytest.mark.parametrize("value", [350, 0])
def test_strength_display(value):
    q = parse_config_value(np.float16(value), "yield_strength", "metric_engineering")
    assert UnitFormatter().format_quantity(q, "Pa") == f"{value * 10**6:.4f} pascal"


def test_strength_array():
    q = TrackedQuantity(np.array([350, 0], dtype=np.float16), "MPa")
    np.testing.assert_array_equal(q.to("Pa").magnitude, [350000000, 0])


@pytest.mark.parametrize(
    "field,unit", [("temperature", "C"), ("pressure", " "), ("mass", "m")]
)
def test_explicit_dimensions(field, unit):
    with pytest.raises(ValueError, match=field):
        parse_config_value(
            -300 if field == "temperature" else 1, field, explicit_unit=unit
        )


def test_moment_scale():
    q = parse_config_section({"moment": 50}, "metric_engineering")["moment"]
    assert q.to("N*m").magnitude == 50000


def test_moment_must_be_finite():
    with pytest.raises(ValueError, match="moment"):
        parse_config_value(float("nan"), "moment")


@pytest.mark.parametrize("reading", [np.ma.masked, [], np.array([1, 2])])
@pytest.mark.parametrize(
    "convert,units",
    [
        (convert_speed, ("m/s", "knots")),
        (convert_energy_units, ("MWH", "BTU")),
    ],
)
def test_scalar_observation(convert, units, reading):
    with pytest.raises(ValueError, match="value"):
        convert(reading, *units)


@pytest.mark.parametrize(
    "output", ["format_quantity", "format_with_provenance", "json", "text", "csv"]
)
def test_revalidate_output(output):
    q = TrackedQuantity([1.0, 2.0], "m")
    log = CalculationAuditLog()
    log.add_output("length", q)
    q.magnitude[1] = np.nan
    formatter = UnitFormatter()
    with pytest.raises(ValueError):
        if output.startswith("format"):
            getattr(formatter, output)(q)
        elif output == "csv":
            log.to_csv()
        else:
            formatter.export_audit_trail(log, output)


def test_revalidate_temperature():
    q = TrackedQuantity([1.0], "K")
    q.magnitude[0] = -1
    with pytest.raises(ValueError):
        UnitFormatter().format_quantity(q)


@pytest.mark.parametrize("value", [np.float32(100.5), np.int64(100)])
def test_scalar_json(value):
    log = CalculationAuditLog()
    log.add_input("load", TrackedQuantity(value, "kN"))
    record = json.loads(UnitFormatter().export_audit_trail(log))["inputs"]["load"]
    assert record["unit"] == "kilonewton"
    assert record["magnitude"] == value.item()
    assert type(record["magnitude"]) is type(value.item())


def test_moment_limit():
    values = np.array([50000], dtype=np.int32)
    moment = TrackedQuantity(values, "N") * TrackedQuantity(values, "mm")
    assert (moment < TrackedQuantity(1000, "kN*m")).tolist() == [False]
    np.testing.assert_allclose(moment.to("kN*m").magnitude, [2500])


@pytest.mark.parametrize("difference", [10, -10])
def test_kelvin_difference(difference):
    delta = TrackedQuantity(290 + difference, "K") - TrackedQuantity(290, "K")
    si = UnitSystemPolicy("SI")
    result = si.enforce(delta, "temperature")
    assert result.magnitude == difference
    assert str(result.units) == "delta_degree_Celsius"
    assert si.validate(result, "temperature")
    assert result.to("K").to("degF").magnitude == pytest.approx(difference * 1.8)


def test_temperature_equality():
    freezing = TrackedQuantity(0, "degC")
    assert freezing != TrackedQuantity(0, "degF")
    assert freezing != TrackedQuantity(0, "delta_degC")
    assert freezing == TrackedQuantity(32, "degF")
    assert (freezing == TrackedQuantity([0, 32], "degF")).tolist() == [False, True]


@pytest.mark.parametrize(
    "unit, values, expected",
    [
        ("degF", [32, 32.125, 32.25], [True, False, False]),
        ("degC", [0, 0.0625, 0], [True, False, True]),
    ],
)
def test_pint_temperature_equality_before_kelvin_rounding(unit, values, expected):
    freezing = TrackedQuantity(0, "degC")
    readings = get_registry().Quantity(np.array(values, dtype=np.float16), unit)
    np.testing.assert_array_equal(freezing == readings, expected)
    np.testing.assert_array_equal(freezing != readings, np.logical_not(expected))
    assert readings.magnitude.dtype == np.float16


def test_pint_temperature_comparison_checks_absolute_zero_before_rounding():
    readings = get_registry().Quantity(np.array([-273.25], dtype=np.float16), "degC")
    with pytest.raises(ValueError, match=r"other\[0\] must be at least"):
        operator.eq(TrackedQuantity(0, "K"), readings)


def test_kelvin_difference_is_an_interval():
    span = TrackedQuantity(300, "K") - TrackedQuantity(290, "K")
    reading = TrackedQuantity(10, "K")
    assert span == TrackedQuantity(10, "delta_K")
    assert span != reading
    assert span.to("degC").magnitude == 10
    assert reading.to("degC").magnitude == pytest.approx(-263.15)


@pytest.mark.parametrize("value, unit", [(30, "deg"), (50, "percent"), (5, "km")])
def test_float_preserves_named_unit_magnitude(value, unit):
    assert float(TrackedQuantity(value, unit)) == value


def test_scaled_ratio():
    assert float(TrackedQuantity(1, "m") / TrackedQuantity(100, "cm")) == 1


@pytest.mark.parametrize("unit", ["K", "mK", "degR", "degC", "degF"])
@pytest.mark.parametrize("sign", [1, -1])
def test_heat_ratio_preserves_absolute_temperature(unit, sign):
    base = TrackedQuantity(np.int32(290), "K")
    span = (TrackedQuantity(300, "K") - base).to(unit)
    # Assumed specific heat. A 10 K rise needs 2 * 4186 * 10 = 83720 J.
    heat = TrackedQuantity(2, "kg") * TrackedQuantity(4186, "J/(kg*K)") * span
    reference = TrackedQuantity(83720, "J")
    assert heat.to("J").magnitude == pytest.approx(83720)
    heat = sign * heat
    gain = heat / reference
    assert float(gain) == pytest.approx(sign)
    si = UnitSystemPolicy("SI")
    for scale in (
        lambda: base * gain,
        lambda: gain * base,
        lambda: base / gain,
        lambda: base * heat / reference,
        lambda: base / reference * heat,
    ):
        if sign < 0:
            with pytest.raises(ValueError, match="at least"):
                scale()
        else:
            reading = si.enforce(scale(), "temperature")
            assert str(reading.units) == "degree_Celsius"
            assert reading.magnitude == pytest.approx(16.85)
            assert reading.magnitude < 20
            assert si.validate(reading, "temperature")
    assert span / gain == sign * span
    assert gain * span == sign * span


@pytest.mark.parametrize("unit", ["K", "mK", "degR", "degC", "degF"])
@pytest.mark.parametrize("sign", [1, -1])
def test_left_to_right_heat_ratio(unit, sign):
    base = TrackedQuantity(np.int32(290), "K")
    span = (TrackedQuantity(300, "K") - base).to(unit)
    mass = TrackedQuantity(2, "kg")
    cp = TrackedQuantity(4186, "J/(kg*K)")  # Assumed for this example.
    reference = TrackedQuantity(sign * 83720, "J")
    # 290 * 2 * 4186 * 10 / (±83720) = ±290 K.
    if sign < 0:
        with pytest.raises(ValueError, match="at least"):
            base * mass * cp * span / reference
        return
    si = UnitSystemPolicy("SI")
    reading = si.enforce(base * mass * cp * span / reference, "temperature")
    assert str(reading.units) == "degree_Celsius"
    assert reading.magnitude == pytest.approx(16.85)
    assert reading.magnitude < 20
    assert si.validate(reading, "temperature")


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("via", ["heat", "ratio", "reciprocal"])
def test_recover_signed_interval(sign, via):
    start = TrackedQuantity(np.int32(20), "degC")
    drop = start - TrackedQuantity(20 - sign * 10, "degC")
    if via == "heat":
        capacity = TrackedQuantity(np.int32(8372), "J/K")
        heat = capacity * drop
        assert heat.to("J").magnitude == pytest.approx(sign * 83720)
        recovered = heat / capacity
    else:
        base = TrackedQuantity(290, "K")
        ratio = drop / base if via == "ratio" else drop * (1 / base)
        recovered = ratio * base
    assert recovered == drop
    si = UnitSystemPolicy("SI")
    reading = si.enforce(start - recovered, "temperature")
    assert str(reading.units) == "degree_Celsius"
    assert reading.magnitude == pytest.approx(20 - sign * 10)
    assert (reading.magnitude >= 20) == (sign < 0)
    assert si.validate(reading, "temperature")


def test_mixed_temperature_ratio_scales_integer_arrays():
    gain = TrackedQuantity(np.array([0, 1000, 2000], dtype=np.int32), "delta_mK/K")
    base = TrackedQuantity(np.int32(290), "K")
    expected = TrackedQuantity([0, 290, 580], "K")
    assert (base * gain == expected).all()
    assert (gain * base == expected).all()
    interval = TrackedQuantity(-10, "delta_K")
    assert interval / TrackedQuantity(1000, "delta_mK/K") == interval
    with pytest.raises(ValueError, match="at least"):
        base * -gain


@pytest.mark.parametrize("unit", ["mK", "degR"])
def test_interval_ratio_preserves_absolute_reading(unit):
    base = TrackedQuantity(np.int32(290), "K")
    span = TrackedQuantity(300, "K") - base
    converted = span.to(unit)
    gain = span / converted
    assert float(gain) == pytest.approx(1)
    si = UnitSystemPolicy("SI")
    for adjusted in (
        base * gain,
        gain * base,
        base / gain,
        base * span / converted,
        base / converted * span,
    ):
        reading = si.enforce(adjusted, "temperature")
        assert reading.magnitude == pytest.approx(16.85)
        assert str(reading.units) == "degree_Celsius"
        assert si.validate(reading, "temperature")
        assert not (reading.magnitude >= 20)


@pytest.mark.parametrize("unit", ["mK", "degR"])
def test_interval_ratio_preserves_absolute_zero_limit(unit):
    base = TrackedQuantity(290, "K")
    span = TrackedQuantity(300, "K") - base
    converted = span.to(unit)
    for adjusted in (
        base * (span / converted),
        base * span / converted,
        base / converted * span,
    ):
        with pytest.raises(ValueError, match="at least"):
            -adjusted
    with pytest.raises(ValueError, match="at least"):
        base * -span / converted
    with pytest.raises(ValueError, match="at least"):
        base / converted * -span


def test_interval_ratio_scales_arrays_without_changing_temperature_kind():
    base = TrackedQuantity(np.int32(290), "K")
    span = TrackedQuantity(np.array([10, 20], dtype=np.int32), "delta_K")
    reference = TrackedQuantity(10_000, "delta_mK")
    gain = span / reference
    for adjusted in (base * gain, base * span / reference, base / reference * span):
        assert (adjusted == TrackedQuantity([290, 580], "K")).all()
    assert (gain * -span == TrackedQuantity([-10, -40], "delta_K")).all()


def test_text_operand():
    with pytest.raises(TypeError):
        TrackedQuantity(3, "m") * "2"


def test_zero_area():
    with pytest.raises(ValueError):
        TrackedQuantity([20, 30], "kN") / TrackedQuantity([0, 10], "m**2")


def test_negative_kelvin():
    with pytest.raises(ValueError):
        -TrackedQuantity(1, "K")


def test_strict_policy_rechecks_temperature():
    q = TrackedQuantity([20.0], "degC")
    q.magnitude[0] = -280
    with pytest.raises(ValueError):
        UnitSystemPolicy("SI", strict=True).enforce(q, "temperature")


def test_impossible_temperature():
    with pytest.raises(ValueError):
        TrackedQuantity(20, "degC") + TrackedQuantity(-300, "delta_degC")


def test_csv_readings():
    log = CalculationAuditLog()
    values = np.arange(1001)
    log.add_input("load", TrackedQuantity(values, "N"))
    (row,) = csv.DictReader(io.StringIO(log.to_csv()))
    assert row["name"] == "load"
    assert json.loads(row["magnitude"]) == values.tolist()


@pytest.mark.parametrize("unit, expected", [("degR", 18), ("mK", 10_000)])
@pytest.mark.parametrize("sign", [1, -1])
def test_interval_survives_conversion_and_arithmetic(unit, expected, sign):
    # NIST SP 811, Appendix B.9 and Table 5: 1 K spans 1.8 °R or 1000 mK.
    base = TrackedQuantity(np.int32(290), "K")
    difference = TrackedQuantity(290 + sign * 10, "K") - base
    converted = difference.to(unit)
    assert converted.magnitude == pytest.approx(sign * expected)
    restored = TrackedQuantity.from_dict(converted.to_dict())
    remaining = (base - restored).to("degC")
    assert remaining.magnitude == pytest.approx(16.85 - sign * 10)
    assert str(remaining.units) == "degree_Celsius"
    assert restored == difference
    assert restored + base.to("degC") == TrackedQuantity(290 + sign * 10, "K")
    assert (base.to("degF") - restored) == remaining


@pytest.mark.parametrize(
    "points, intervals, shape",
    [
        ([10, 20, 30], [1, 2, 3], (3,)),
        ([[10], [20]], [1, 2, 3], (2, 3)),
        (10, [1, 2], (2,)),
        ([], 1, (0,)),
    ],
)
def test_temperature_kind_mismatch_broadcasts(points, intervals, shape):
    absolute = TrackedQuantity(points, "degC")
    delta = TrackedQuantity(intervals, "delta_degC")
    for left, right in [(absolute, delta), (delta, absolute)]:
        unequal = left != right
        assert unequal.shape == shape
        assert np.count_nonzero(unequal) == np.prod(shape)
        np.testing.assert_equal(left == right, np.zeros(shape, dtype=bool))


@pytest.mark.parametrize("unit", ["K", "degC", "degF"])
def test_missing_temperature_readings_are_refused(unit):
    readings = np.ma.array([1.0, 2.0, 3.0], mask=[0, 1, 0])
    for missing in (readings[1], readings, np.ma.masked_all((3, 1))):
        with pytest.raises(ValueError, match="value"):
            TrackedQuantity(missing, unit)


def test_temperature_comparison_rechecks_masks():
    left = TrackedQuantity(np.ma.array([1.0, 2.0], mask=False), "K")
    right = TrackedQuantity([1.0, 2.0], "K")
    left.magnitude[1] = np.ma.masked
    with pytest.raises(ValueError, match=r"value\[1\]"):
        operator.eq(left, right)
    with pytest.raises(ValueError, match=r"other\[1\]"):
        operator.ne(right, left)


def test_invalid_temperature_inputs_before_coercion():
    for bad in (
        np.timedelta64(1, "ns"), np.timedelta64(1, "D"), np.datetime64("2000"),
        timedelta(days=1), datetime(2000, 1, 1), True, np.bool_(False),
        np.nan, None, 1 + 0j, "invalid", np.ma.masked,
    ):
        with pytest.raises(ValueError, match="value"):
            TrackedQuantity(bad, "K")
        with pytest.raises(ValueError, match="value"):
            TrackedQuantity([[1, bad]], "K")
        with pytest.raises(ValueError, match="other"):
            operator.mul(TrackedQuantity(1, "K"), [1, bad])
        for compare in (operator.eq, operator.ne):
            with pytest.raises((TypeError, ValueError), match="other"):
                compare(TrackedQuantity(1, "K"), bad)
