# ABOUTME: seawater_properties MCP adapter (#285): fixture cases, refusals, provenance.
# ABOUTME: Fixture tests/fixtures/mcp/seawater_properties.json feeds the website parity suite.
import json
import math
from pathlib import Path

import pytest

from assetutilities.constants.seawater_mcp import (
    INPUT_SCHEMA,
    OUTPUT_FIELDS,
    TOOL_NAME,
    ToolInputError,
    mcp_tool,
)

FIXTURE = (
    Path(__file__).resolve().parents[2] / "fixtures" / "mcp" / "seawater_properties.json"
)
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]

BASE = {"temperature_c": 15.0, "salinity_g_per_kg": 35.0}


def _tolerance(tol, kind, key):
    value = tol.get(kind)
    return value.get(key) if isinstance(value, dict) else value


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_fixture_case(case):
    result = mcp_tool(case["input"])["result"]
    tol = case["tolerance"]
    for key, expected in case["expected"].items():
        abs_tol = _tolerance(tol, "abs", key)
        rel_tol = _tolerance(tol, "rel", key)
        assert abs_tol is not None or rel_tol is not None, key
        if abs_tol is not None:
            assert result[key] == pytest.approx(expected, abs=abs_tol), key
        else:
            assert result[key] == pytest.approx(expected, rel=rel_tol), key


def test_ittc_point_is_closer_than_the_stated_tolerance():
    # The issue's test case: kinematic viscosity about 1.1883e-6 m2/s.
    # The pre-#285 salinity factor gave 1.1582e-6 (2.5 % low); this guards it.
    nu = mcp_tool(BASE)["result"]["kinematic_viscosity_m2_s"]
    assert abs(nu / 1.1883e-6 - 1.0) < 0.002


def test_fixture_names_this_tool():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["tool"] == TOOL_NAME


def test_result_carries_method_reference_tolerance_and_version():
    out = mcp_tool(BASE)
    assert out["tool"] == TOOL_NAME
    assert set(OUTPUT_FIELDS) == set(out["result"]) == set(out["tolerance"])
    assert "Sharqawy" in out["source"]["method_reference"]
    assert "UNESCO" in out["source"]["method_reference"]
    assert "package_version" in out
    assert all(math.isfinite(v) for v in out["result"].values())


def test_every_schema_field_states_units():
    for name, spec in INPUT_SCHEMA["properties"].items():
        assert "[" in spec["description"] and "]" in spec["description"], name


@pytest.mark.parametrize(
    "change, field",
    [
        ({"temperature_c": -0.1}, "temperature_c"),
        ({"temperature_c": 40.1}, "temperature_c"),
        ({"salinity_g_per_kg": -1}, "salinity_g_per_kg"),
        ({"salinity_g_per_kg": 42.5}, "salinity_g_per_kg"),
        ({"temperature_c": float("nan")}, "temperature_c"),
        ({"temperature_c": float("inf")}, "temperature_c"),
        ({"salinity_g_per_kg": "35"}, "salinity_g_per_kg"),
        ({"salinity_g_per_kg": True}, "salinity_g_per_kg"),
        ({"pressure_dbar": 100}, "pressure_dbar"),
    ],
)
def test_out_of_range_input_is_refused_with_field_name(change, field):
    with pytest.raises(ToolInputError) as err:
        mcp_tool({**BASE, **change})
    assert err.value.field == field


@pytest.mark.parametrize("missing", ["temperature_c", "salinity_g_per_kg"])
def test_missing_required_input_is_refused(missing):
    payload = dict(BASE)
    del payload[missing]
    with pytest.raises(ToolInputError) as err:
        mcp_tool(payload)
    assert err.value.field == missing


def test_non_object_payload_is_refused():
    with pytest.raises(ToolInputError) as err:
        mcp_tool([15, 35])
    assert err.value.field == "payload"


def test_range_limits_are_accepted_not_clipped():
    out = mcp_tool({"temperature_c": 40, "salinity_g_per_kg": 42})
    assert out["inputs"] == {"temperature_c": 40.0, "salinity_g_per_kg": 42.0}
