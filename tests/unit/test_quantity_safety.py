"""Regression cases for engineering unit conversions, operations and audit records.

Scale factors use NIST SP 811 (2008), Table 5 and Appendix B, and the gas
multiples in units.registry (EIA Monthly Energy Review, Table A4).
Temperature anchors: https://www.nist.gov/pml/owm/si-units-temperature
"""

import csv
import io
import json

import numpy as np
import pytest

from assetutilities.units import CalculationAuditLog, TrackedQuantity, UnitSystemPolicy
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


def test_scaled_ratio():
    assert float(TrackedQuantity(1, "m") / TrackedQuantity(100, "cm")) == 1


def test_text_operand():
    with pytest.raises(TypeError):
        TrackedQuantity(3, "m") * "2"


@pytest.mark.parametrize("values", [[350, False], ((350, np.bool_(False)),)])
def test_mixed_readings(values):
    with pytest.raises(ValueError, match="value"):
        TrackedQuantity(values, "MPa")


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
