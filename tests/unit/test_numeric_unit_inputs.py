"""Unit conversion regression tests for #340."""

import inspect
import math
import operator

import numpy as np
import pytest

from assetutilities.constants import conversions as conv
from assetutilities.units import TrackedQuantity, unit_checked
from assetutilities.units.domains import metocean
from assetutilities.units.domains.energy import convert_energy_units
from assetutilities.units.input_parser import parse_config_section, parse_config_value

NONFINITE = (math.nan, math.inf, -math.inf)
MASS = (
    conv.kg_to_lb,
    conv.lb_to_kg,
    conv.kg_to_tonne,
    conv.tonne_to_kg,
    conv.tonne_to_short_ton,
    conv.short_ton_to_tonne,
)
CONVERSIONS = [
    conv.psi_to_mpa,
    conv.mpa_to_psi,
    conv.bar_to_mpa,
    conv.mpa_to_bar,
    conv.kpa_to_psi,
    conv.psi_to_kpa,
    conv.ft_to_m,
    conv.m_to_ft,
    conv.mm_to_inch,
    conv.inch_to_mm,
    conv.n_to_kn,
    conv.kn_to_n,
    conv.n_to_lbf,
    conv.lbf_to_n,
    conv.kn_to_kip,
    conv.kip_to_kn,
    *MASS,
    conv.kelvin_to_celsius,
    conv.celsius_to_kelvin,
    conv.celsius_to_fahrenheit,
    conv.fahrenheit_to_celsius,
]


def check_error(fn, name, bad, *args):
    with pytest.raises(ValueError) as exc:
        fn(bad, *args)
    message = str(exc.value)
    assert name in message and str(bad) in message and "must" in message


@pytest.mark.parametrize("fn", CONVERSIONS)
@pytest.mark.parametrize("bad", NONFINITE)
def test_conversions(fn, bad):
    check_error(fn, next(iter(inspect.signature(fn).parameters)), bad)


@pytest.mark.parametrize("fn", MASS)
def test_mass(fn):
    check_error(fn, next(iter(inspect.signature(fn).parameters)), -1)


@pytest.mark.parametrize(
    "fn,units",
    [
        (metocean.convert_speed, ("m/s",)),
        (metocean.convert_pressure, ("atm",)),
        (metocean.convert_length, ("feet",)),
        (metocean.convert_temperature, ("celsius",)),
        (convert_energy_units, ("KWH", "MWH")),
    ],
)
@pytest.mark.parametrize("bad", NONFINITE)
def test_domains(fn, units, bad):
    check_error(fn, "value", bad, *units)


@pytest.mark.parametrize(
    "fn,unit,bad",
    [
        (conv.kelvin_to_celsius, "kelvin", -1),
        (conv.celsius_to_kelvin, "celsius", -274),
        (conv.celsius_to_fahrenheit, "celsius", -274),
        (conv.fahrenheit_to_celsius, "fahrenheit", -460),
    ],
)
def test_absolute_zero(fn, unit, bad):
    check_error(fn, unit, bad)
    check_error(metocean.convert_temperature, "value", bad, unit)
    pint_unit = {"celsius": "degC", "fahrenheit": "degF", "kelvin": "K"}[unit]
    check_error(TrackedQuantity, "value", bad, pint_unit)


@pytest.mark.parametrize("bad", [*NONFINITE, -1])
@pytest.mark.parametrize(
    "field", ["mass", "diameter", "water_depth", "youngs_modulus", "wave_height"]
)
def test_physical_config_fields(field, bad):
    check_error(parse_config_value, field, bad, field)
    with pytest.raises(ValueError, match=field):
        parse_config_section({field: bad})
    with pytest.raises(ValueError, match=field):
        parse_config_value(bad, field, explicit_unit="m")


@pytest.mark.parametrize("bad", NONFINITE)
def test_bad_magnitude_in_array(bad):
    check_error(TrackedQuantity, "value", bad, "m")
    with pytest.raises(ValueError, match=r"value\[1\]") as exc:
        TrackedQuantity(np.array([1, bad]), "ft")
    assert str(bad) in str(exc.value)


@pytest.mark.parametrize(
    "fn", [operator.mul, operator.truediv, operator.pow, operator.lt, operator.eq]
)
@pytest.mark.parametrize("bad", NONFINITE)
def test_invalid_operand(fn, bad):
    with pytest.raises(ValueError, match="exponent" if fn is operator.pow else "other") as exc:
        fn(TrackedQuantity(1, ""), bad)
    assert str(bad) in str(exc.value)


def test_reflected_and_mutable_operands():
    with pytest.raises(ValueError, match="other"):
        math.inf / TrackedQuantity(2, "s")
    distance = TrackedQuantity([1.0, 2.0], "ft")
    distance.magnitude[0] = math.inf
    with pytest.raises(ValueError, match="value"):
        distance.to("m")


def test_raw_decorated_argument_cannot_bypass_check():
    @unit_checked(gap="m")
    def is_clear(gap):
        return gap > 0

    check_error(is_clear, "gap", math.inf)
    assert is_clear(-1) is False


def test_signed_values_and_zero():
    check_error(metocean.convert_speed, "value", -1, "knots")
    assert metocean.convert_speed(0, "knots") == 0
    assert metocean.convert_temperature(-459.67, "fahrenheit", "kelvin") == pytest.approx(0)
    assert conv.celsius_to_fahrenheit(-40) == -40
    assert conv.kelvin_to_celsius(0) == -273.15
    assert conv.lb_to_kg(2) == pytest.approx(0.90718474)
    assert conv.ft_to_m(-2) == pytest.approx(-0.6096)
    assert conv.n_to_kn(-2000) == -2
    assert conv.bar_to_mpa(-1) == pytest.approx(-0.1)
    assert convert_energy_units(-1000, "KWH", "MWH") == pytest.approx(-1)
    assert parse_config_value(-2, "stress").magnitude == -2
    assert TrackedQuantity(-5, "delta_degC").magnitude == -5


def test_array_conversion_keeps_signed_coordinates_and_names_bad_index():
    assert conv.ft_to_m(np.array([-1, 1])).tolist() == pytest.approx([-0.3048, 0.3048])
    with pytest.raises(ValueError, match=r"ft\[1\].*nan"):
        conv.ft_to_m(np.array([1, math.nan]))


def test_absolute_temperature_from_config():
    check_error(parse_config_value, "temperature", -274, "temperature")


def test_raw_array_with_units():
    @unit_checked(gaps="m")
    def all_clear(gaps):
        return np.all(gaps > 0)

    with pytest.raises(ValueError, match=r"gaps\[1\].*inf"):
        all_clear(np.array([1, math.inf]))


def test_raw_temperature_and_numpy_scalar():
    @unit_checked(temperature="K")
    def below_freezing(temperature):
        return temperature < 273.15

    check_error(below_freezing, "temperature", np.float32(math.nan))
    check_error(below_freezing, "temperature", -1)
    assert below_freezing(0)


def test_infinite_exponent_names_parameter():
    with pytest.raises(ValueError, match="exponent.*finite.*inf"):
        TrackedQuantity(1, "") ** math.inf


def test_invalid_temperature_array_entry_is_located():
    with pytest.raises(ValueError, match=r"value\[1\].*-300"):
        TrackedQuantity([0, -300], "degC")


@pytest.mark.parametrize("operation", [abs, operator.neg])
@pytest.mark.parametrize("bad", [*NONFINITE, -1])
def test_unary_operation_checks_mutated_temperature(operation, bad):
    temperature = TrackedQuantity([0.0], "K")
    temperature.magnitude[0] = bad
    with pytest.raises(ValueError, match=r"value\[0\].*must") as exc:
        operation(temperature)
    assert str(bad) in str(exc.value)


@pytest.mark.parametrize("bad", [*NONFINITE, -1])
def test_numpy_config_dimension(bad):
    check_error(parse_config_value, "diameter", np.float32(bad), "diameter")


@pytest.mark.parametrize("value", [np.bool_(True), True, [10, True], (10, np.bool_(False))])
def test_boolean_magnitude_refused_before_coercion(value):
    @unit_checked(load="kN")
    def total(load):
        return np.sum(load)

    with pytest.raises(ValueError, match="load"):
        total(value)


def test_tracked_sequence_cannot_hide_boolean_magnitude():
    with pytest.raises(ValueError, match=r"value\[1\]"):
        TrackedQuantity([10, True], "kN")


@pytest.mark.parametrize(
    "bad",
    [np.ma.masked, np.ma.array([10, 20], mask=[0, 1]), np.timedelta64(1, "ns"), None],
)
def test_tracked_load_refuses_missing_or_duration_before_conversion(bad):
    with pytest.raises(ValueError, match="value"):
        TrackedQuantity(bad, "kN")


@pytest.mark.parametrize(
    "bad",
    [
        np.ma.masked,
        np.ma.array([10, 20], mask=[0, 1]),
        np.timedelta64(1, "ns"),
        np.datetime64("2026-12-01"),
        None,
        "bad",
    ],
)
def test_declared_load_cannot_bypass_validation(bad):
    @unit_checked(load="kN")
    def echo(load):
        return load

    with pytest.raises(ValueError, match="load"):
        echo(bad)
