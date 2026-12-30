# ABOUTME: lifecycle_cost MCP adapter (#288): fixture cases, refusals, provenance.
# ABOUTME: Fixture tests/fixtures/mcp/lifecycle_cost.json feeds the website parity suite.
import json
from pathlib import Path

import pytest

from assetutilities.calculations.lifecycle_cost_mcp import (
    INPUT_SCHEMA,
    OUTPUT_FIELDS,
    TOOL_NAME,
    ToolInputError,
    mcp_tool,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "mcp" / "lifecycle_cost.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]

BASE = {
    "costs": [100, 110, 121],
    "outputs": [10, 11, 12.1],
    "discount_rate": 0.1,
    "life_years": 3,
}


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_fixture_case(case):
    result = mcp_tool(case["input"])["result"]
    for key, expected in case["expected"].items():
        if expected is None:
            assert result[key] is None, key
        else:
            assert result[key] == pytest.approx(expected, rel=case["tolerance"]["rel"]), key


def test_fixture_names_this_tool():
    assert json.loads(FIXTURE.read_text(encoding="utf-8"))["tool"] == TOOL_NAME


def test_issue_288_annual_equivalent_to_three_decimals():
    out = mcp_tool({"costs": [1000], "discount_rate": 0.10, "life_years": 10})
    assert round(out["result"]["annual_equivalent_cost"], 3) == 162.745


def test_result_carries_method_reference_timing_and_version():
    out = mcp_tool(BASE)
    assert out["tool"] == TOOL_NAME
    assert set(OUTPUT_FIELDS) == set(out["result"])
    assert "package_version" in out
    assert "year 0" in out["method"]["timing"]
    assert "not discounted" in out["method"]["timing"]
    reference = out["source"]["method_reference"]
    assert "discounted cash flow" in reference
    assert "BS ISO 15663-2:2001" in reference
    assert "clause text has not been checked" in reference
    assert "not_evaluated" not in out


def test_levelized_cost_not_evaluated_without_outputs():
    payload = {k: v for k, v in BASE.items() if k != "outputs"}
    out = mcp_tool(payload)
    assert out["result"]["levelized_cost"] is None
    assert "levelized_cost" in out["not_evaluated"]
    # Year 0 undiscounted: 100 + 110 / 1.1 + 121 / 1.21 = 300.
    assert out["result"]["npv_of_costs"] == pytest.approx(300.0, rel=1e-12)


def test_inputs_are_echoed_as_floats_and_integer_life():
    out = mcp_tool(BASE)
    assert out["inputs"]["costs"] == [100.0, 110.0, 121.0]
    assert out["inputs"]["life_years"] == 3


def test_every_schema_field_states_units():
    for name, spec in INPUT_SCHEMA["properties"].items():
        assert "[" in spec["description"] and "]" in spec["description"], name


@pytest.mark.parametrize(
    "change, field",
    [
        ({"costs": []}, "costs"),
        ({"costs": 100}, "costs"),
        ({"costs": [100] * 201, "outputs": [1] * 201}, "costs"),
        ({"costs": [100, float("nan"), 121]}, "costs[1]"),
        ({"costs": [100, "110", 121]}, "costs[1]"),
        ({"costs": [100, True, 121]}, "costs[1]"),
        ({"costs": [100, 110, 2e15]}, "costs[2]"),
        ({"outputs": [10, 11]}, "outputs"),
        ({"outputs": [10, -1, 12.1]}, "outputs[1]"),
        ({"outputs": [0, 0, 0]}, "outputs"),
        ({"discount_rate": -1.0}, "discount_rate"),
        ({"discount_rate": -1.5}, "discount_rate"),
        ({"discount_rate": 1.01}, "discount_rate"),
        ({"discount_rate": float("inf")}, "discount_rate"),
        ({"discount_rate": "0.1"}, "discount_rate"),
        ({"life_years": 0}, "life_years"),
        ({"life_years": 201}, "life_years"),
        ({"life_years": 2.5}, "life_years"),
        ({"life_years": True}, "life_years"),
        ({"residual_value": 10}, "residual_value"),
    ],
)
def test_out_of_range_input_is_refused_with_field_name(change, field):
    with pytest.raises(ToolInputError) as err:
        mcp_tool({**BASE, **change})
    assert err.value.field == field


@pytest.mark.parametrize(
    "payload",
    [
        # (1 + r)**-n = 100**200 overflows in annual_equivalent_cost.
        {"costs": [100], "discount_rate": -0.99, "life_years": 200},
        # 0.01**199 underflows to zero in net_present_value.
        {"costs": [100] * 200, "discount_rate": -0.99, "life_years": 1},
        # 0.02**199 is subnormal: 1e15 / it is not finite.
        {"costs": [1e15] * 200, "discount_rate": -0.98, "life_years": 1},
    ],
)
def test_rate_near_minus_one_over_long_life_is_refused_not_raised(payload):
    with pytest.raises(ToolInputError) as err:
        mcp_tool(payload)
    assert err.value.field == "discount_rate"


@pytest.mark.parametrize("missing", ["costs", "discount_rate", "life_years"])
def test_missing_required_input_is_refused(missing):
    payload = dict(BASE)
    del payload[missing]
    with pytest.raises(ToolInputError) as err:
        mcp_tool(payload)
    assert err.value.field == missing


def test_non_object_payload_is_refused():
    with pytest.raises(ToolInputError) as err:
        mcp_tool([100, 0.1, 3])
    assert err.value.field == "payload"
