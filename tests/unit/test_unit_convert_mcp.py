# ABOUTME: unit_convert MCP adapter (#286): fixture cases, refusals, unit sources.
# ABOUTME: Fixture tests/fixtures/mcp/unit_convert.json feeds the website parity suite.
import datetime
import decimal
import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from assetutilities.units import registry
from assetutilities.units.unit_convert_mcp import (
    CUSTOM_UNITS,
    INPUT_SCHEMA,
    TOOL_NAME,
    ToolInputError,
    mcp_tool,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mcp" / "unit_convert.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))


def convert(value, from_unit, to_unit):
    return mcp_tool({"value": value, "from_unit": from_unit, "to_unit": to_unit})


def refused_field(payload):
    with pytest.raises(ToolInputError) as error:
        mcp_tool(payload)
    return error.value.field


@pytest.mark.parametrize("case", DATA["cases"], ids=lambda c: c["name"])
def test_fixture_case(case):
    out = mcp_tool(case["input"])
    assert out["tool"] == DATA["tool"] == TOOL_NAME
    assert out["result"]["value"] == pytest.approx(
        case["expected"]["value"], rel=case["tolerance"]["rel"]
    )
    json.dumps(out, allow_nan=False)


@pytest.mark.parametrize("case", DATA["refusals"], ids=lambda c: c["name"])
def test_fixture_refusal(case):
    assert refused_field(case["input"]) == case["field"]


def test_incompatible_units_name_both_dimensions():
    with pytest.raises(ToolInputError, match=r"\[length\].*\[time\]"):
        convert(1, "m", "s")


def test_every_custom_definition_has_a_source_and_matches_the_registry():
    ureg = Mock()
    registry._define_custom_units(ureg)
    coded = [call.args[0].split(" = ") for call in ureg.define.call_args_list]
    assert {name: rest[0].replace(" * ", " ") for name, *rest in coded} == {
        k: v[0] for k, v in CUSTOM_UNITS.items()
    }
    assert all(v[1] for v in CUSTOM_UNITS.values())


@pytest.mark.parametrize("unit", CUSTOM_UNITS)
def test_custom_unit_round_trip_reports_its_source(unit):
    out = convert(2.5, unit, "J")
    assert [u["unit"] for u in out["custom_units"]] == [unit]
    back = convert(out["result"]["value"], "J", unit)
    assert back["result"]["value"] == pytest.approx(2.5, rel=1e-12)


def test_us_therm_does_not_claim_the_custom_therm_source():
    # NIST SP 811, Appendix B.8 distinguishes the US therm.
    out = convert(1, "US_therm", "J")
    assert out["result"]["value"] == pytest.approx(105_480_400)
    assert out["custom_units"] == []


def test_prefixed_custom_therm_keeps_its_source():
    out = convert(1, "J", "ktherm")
    assert [u["unit"] for u in out["custom_units"]] == ["therm"]


def test_tcf_is_a_billion_mcf():
    assert convert(1, "TCF", "MCF")["result"]["value"] == pytest.approx(1e9)


@pytest.mark.parametrize(
    "alias, unit",
    [("bbl", "oil_barrel"), ("barrels", "oil_barrel"), ("Mcf", "thousand_cubic_feet"),
     ("MMscf", "MMCF"), ("MMBtu", "MMBTU"), ("boe", "barrel_of_oil_equivalent")],
)  # fmt: skip
def test_oilfield_spellings(alias, unit):
    out = convert(1, alias, unit)["result"]
    assert out["value"] == pytest.approx(1)
    assert out["from_unit"] == unit


@pytest.mark.parametrize("unit", ["MBTU", "MBtu", "MBOE", "MSCF", "Mbbl", "kbbl", "ksl"])
def test_ambiguous_or_unknown_unit_is_refused(unit):
    assert refused_field({"value": 1, "from_unit": unit, "to_unit": "J"}) == "from_unit"


@pytest.mark.parametrize(
    "unit",
    ["", " ", "m**9**9**9", "m**99", "5*m", "m;s", "__import__('os')", "m.real",
     "(m", "m m", "m" * 65, 3, None],
)  # fmt: skip
def test_malformed_unit_is_refused(unit):
    if unit == "m m":  # pint reads a space as a product: m**2, not a length
        assert refused_field({"value": 1, "from_unit": unit, "to_unit": "m"}) == "to_unit"
    else:
        assert refused_field({"value": 1, "from_unit": unit, "to_unit": "m"}) == "from_unit"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "1", True, None, 10**400])
def test_non_finite_or_non_numeric_value_is_refused(value):
    assert refused_field({"value": value, "from_unit": "m", "to_unit": "ft"}) == "value"


def test_overflow_is_refused():
    assert refused_field({"value": 1e308, "from_unit": "km", "to_unit": "mm"}) == "value"


def test_payload_shape():
    good = {"value": 1, "from_unit": "m", "to_unit": "ft"}
    assert refused_field([1]) == "payload"
    assert refused_field({**good, "precision": 3}) == "precision"
    for key in good:
        assert refused_field({k: v for k, v in good.items() if k != key}) == key


def test_temperature_rules():
    assert convert(-40, "degC", "degF")["result"]["value"] == pytest.approx(-40)
    assert convert(10, "delta_degC", "delta_degF")["result"]["value"] == pytest.approx(18)
    below_zero = {"value": -300, "from_unit": "degC", "to_unit": "K"}
    assert refused_field(below_zero) == "value"
    # In a rate the degree is a difference: 1.8 degF per degC, 0.3048 m per ft.
    gradient = convert(1, "degC/m", "degF/ft")["result"]
    assert gradient["value"] == pytest.approx(1.8 * 0.3048)
    assert "delta" in gradient["from_unit"]
    mixed = {"value": 1, "from_unit": "degC", "to_unit": "delta_degC"}
    assert refused_field(mixed) == "from_unit"


def test_angles_convert_among_themselves():
    assert convert(60, "rpm", "rad/s")["result"]["value"] == pytest.approx(6.283185307)
    assert convert(180, "degree", "rad")["result"]["value"] == pytest.approx(3.141592654)


@pytest.mark.parametrize("unit", ["rad/s", "nanoradian/s", "centiradian/s", "rpm", "turn/s"])
def test_every_angular_unit_is_refused_against_a_frequency(unit):
    assert refused_field({"value": 1, "from_unit": "Hz", "to_unit": unit}) == "to_unit"


def test_compound_units():
    assert convert(1, "kip/ft**2", "kPa")["result"]["value"] == pytest.approx(47.88026)
    assert convert(1, "1/hour", "1/s")["result"]["value"] == pytest.approx(1 / 3600)


def test_notes_state_the_reading_of_ambiguous_units():
    assert "42 US gallon" in convert(1, "bbl/day", "m**3/day")["notes"][0]
    assert "energy equivalents at 1,036 Btu" in convert(1, "MCF", "BOE")["notes"][0]
    assert "short ton" in convert(1, "ton", "kg")["notes"][0]
    assert convert(1, "m", "ft")["notes"] == []


def test_every_schema_field_states_units():
    for name, spec in INPUT_SCHEMA["properties"].items():
        assert "[" in spec["description"] and "]" in spec["description"], name


# 5 psi in MPa. NIST SP 811 (2008), Appendix B.8: psi to Pa, 6.894 757 E+03;
# pint's exact definition gives 6894.757293168361 Pa per psi (#399).
FIVE_PSI_IN_MPA = 5 * 6894.757293168361 / 1e6


@pytest.mark.parametrize(
    "value",
    [np.int8(5), np.int32(5), np.int64(5), np.uint16(5), np.float16(5.0), np.float32(5.0)],
    ids=lambda v: type(v).__name__,
)
def test_numpy_real_scalars_are_accepted(value):
    out = convert(value, "psi", "MPa")
    assert out["result"]["value"] == pytest.approx(FIVE_PSI_IN_MPA, rel=1e-12)
    assert type(out["inputs"]["value"]) is float  # the JSON echo stays a plain float


@pytest.mark.parametrize("value", [np.bool_(True), "5", None, [5], 5j])
def test_non_real_value_is_refused_naming_its_type(value):
    with pytest.raises(ToolInputError, match=type(value).__name__) as error:
        convert(value, "psi", "MPa")
    assert error.value.field == "value"
    assert "finite" not in str(error.value)


@pytest.mark.parametrize("value", [np.float32("nan"), np.float64("inf"), np.float16("-inf")])
def test_non_finite_numpy_value_is_refused(value):
    assert refused_field({"value": value, "from_unit": "m", "to_unit": "ft"}) == "value"


def test_temperature_difference_survives_cancellation():
    # NIST SP 330, section 2. A Celsius interval has the same size in kelvins.
    assert convert(10, "(degC/m)*m", "K")["result"]["value"] == pytest.approx(10)
    assert convert(-10, "K", "degF/ft*ft")["result"]["value"] == pytest.approx(-18)
    assert convert(10, "(degC)", "K")["result"]["value"] == pytest.approx(283.15)


def test_kelvin_interval_survives_cancellation():
    # (K/m)*m is a 10 K interval: 10 K is 18 Rankine or Fahrenheit degrees
    # (10 x 9/5), never the absolute -263.15 degC or -441.67 degF.
    assert convert(10, "(K/m)*m", "K")["result"]["value"] == pytest.approx(10)
    assert convert(10, "(K/m)*m", "degR")["result"]["value"] == pytest.approx(18)
    assert convert(10, "(K/m)*m", "delta_degF")["result"]["value"] == pytest.approx(18)
    assert convert(-10, "K*m/m", "delta_degC")["result"]["value"] == pytest.approx(-10)
    for target in ("degC", "degF"):
        assert refused_field({"value": 10, "from_unit": "(K/m)*m", "to_unit": target}) == (
            "from_unit"
        )
    # An absolute Celsius value cannot become an interval either.
    assert refused_field({"value": 10, "from_unit": "degC", "to_unit": "(K/m)*m"}) == "from_unit"
    # A plain kelvin stays absolute: 10 K is -263.15 degC.
    assert convert(10, "K", "degC")["result"]["value"] == pytest.approx(-263.15)


def test_plane_and_solid_angles_have_different_powers():
    # NIST SP 330, section 5. Convert each angular factor independently.
    assert refused_field({"value": 1, "from_unit": "degree", "to_unit": "sr"}) == "to_unit"
    assert convert(1, "degree**2", "sr")["result"]["value"] == pytest.approx((np.pi / 180)**2)


@pytest.mark.parametrize("field", ["from_unit", "to_unit"])
def test_logarithmic_rate_is_refused_by_field(field):
    payload = {"value": 3, "from_unit": "dB/km", "to_unit": "dB/m"}
    if field == "to_unit":
        payload["from_unit"] = "1/km"
    assert refused_field(payload) == field


@pytest.mark.parametrize(
    "value",
    [
        np.timedelta64(20, "ns"),
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        np.ma.masked,
        datetime.timedelta(days=1),
        datetime.datetime(2026, 1, 1),
        np.complex128(1),
        decimal.Decimal("10"),
        10**400,
    ],
    ids=repr,
)
def test_durations_dates_and_other_non_reals_are_refused(value):
    # A NumPy duration registers as an integer: 20 ns must not become 20 m.
    assert refused_field({"value": value, "from_unit": "m", "to_unit": "ft"}) == "value"
