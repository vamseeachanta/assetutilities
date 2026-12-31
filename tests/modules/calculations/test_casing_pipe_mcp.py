# ABOUTME: casing_rating MCP adapter (#284): fixture cases, refusals, provenance.
# ABOUTME: Fixture tests/fixtures/mcp/casing_rating.json feeds the website parity suite.
import json
import math
from pathlib import Path

import pytest

from assetutilities.calculations.casing_pipe_mcp import (
    INPUT_SCHEMA,
    OUTPUT_FIELDS,
    TOOL_NAME,
    ToolInputError,
    mcp_tool,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "mcp" / "casing_rating.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]

BASE = {"outside_diameter_in": 9.625, "wall_thickness_in": 0.545, "yield_strength_psi": 80000}


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_fixture_case(case):
    result = mcp_tool(case["input"])["result"]
    tol = case["tolerance"]
    for key, expected in case["expected"].items():
        got = result[key]
        if isinstance(expected, str):
            assert got == expected, key
        elif "abs_psi" in tol and key.endswith("_psi"):
            assert got == pytest.approx(expected, abs=tol["abs_psi"]), key
        else:
            assert got == pytest.approx(expected, rel=tol.get("rel", 1e-9)), key


def test_fixture_names_this_tool():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["tool"] == TOOL_NAME


def test_result_carries_method_reference_and_version():
    out = mcp_tool(BASE)
    assert out["tool"] == TOOL_NAME
    assert set(OUTPUT_FIELDS) == set(out["result"])
    assert "API TR 5C3" in out["source"]["method_reference"]
    assert "package_version" in out
    assert out["inputs"]["temperature_f"] == 70.0
    assert all(math.isfinite(v) for v in out["result"].values() if not isinstance(v, str))


def test_every_schema_field_states_units():
    for name, spec in INPUT_SCHEMA["properties"].items():
        assert "[" in spec["description"] and "]" in spec["description"], name


@pytest.mark.parametrize(
    "change, field",
    [
        ({"yield_strength_psi": 39_999}, "yield_strength_psi"),
        ({"yield_strength_psi": 125_001}, "yield_strength_psi"),
        ({"outside_diameter_in": 0.5}, "outside_diameter_in"),
        ({"wall_thickness_in": 0}, "wall_thickness_in"),
        ({"wall_thickness_in": 4.9}, "wall_thickness_in"),
        ({"temperature_f": 401}, "temperature_f"),
        ({"temperature_f": -1}, "temperature_f"),
        ({"yield_strength_psi": float("nan")}, "yield_strength_psi"),
        ({"yield_strength_psi": True}, "yield_strength_psi"),
        ({"grade": "N80"}, "grade"),
    ],
)
def test_out_of_range_input_is_refused_with_field_name(change, field):
    with pytest.raises(ToolInputError) as err:
        mcp_tool({**BASE, **change})
    assert err.value.field == field


def test_missing_required_input_is_refused():
    payload = dict(BASE)
    del payload["yield_strength_psi"]
    with pytest.raises(ToolInputError) as err:
        mcp_tool(payload)
    assert err.value.field == "yield_strength_psi"


def test_non_object_payload_is_refused():
    with pytest.raises(ToolInputError) as err:
        mcp_tool([1, 2])
    assert err.value.field == "payload"


def test_collapse_is_not_derated_but_burst_is():
    cold = mcp_tool(BASE)["result"]
    hot = mcp_tool({**BASE, "temperature_f": 300})["result"]
    assert hot["collapse_psi"] == cold["collapse_psi"]
    assert hot["burst_psi"] == pytest.approx(cold["burst_psi"] * 0.97)


def test_hot_rating_identifies_assumed_temperature_curve():
    out = mcp_tool({**BASE, "temperature_f": 400})
    method = out["method"]["temperature_derating"].lower()
    assert "assumed" in method and "industry practice" not in method
    assert "material-specific verification" in method
    assert out["result"]["derating_factor"] == pytest.approx(0.94)
    assert out["result"]["burst_psi"] == pytest.approx(7451.64, abs=0.005)
