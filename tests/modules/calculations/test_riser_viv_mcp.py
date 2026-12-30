# ABOUTME: riser_viv_screen MCP adapter (#287): fixture cases, refusals, provenance.
# ABOUTME: Fixture tests/fixtures/mcp/riser_viv_screen.json feeds the website parity suite.
import json
from pathlib import Path

import pytest

from assetutilities.calculations.riser_viv_mcp import (
    INPUT_SCHEMA,
    OUTPUT_FIELDS,
    TOOL_NAME,
    ToolInputError,
    mcp_tool,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "mcp" / "riser_viv_screen.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]

BASE = {"current_m_s": 1.0, "outside_diameter_m": 0.5, "natural_frequency_hz": 0.4}


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_fixture_case(case):
    result = mcp_tool(case["input"])["result"]
    for key, expected in case["expected"].items():
        if isinstance(expected, bool):
            assert result[key] is expected, key
        else:
            assert result[key] == pytest.approx(expected, rel=case["tolerance"]["rel"]), key


def test_fixture_names_this_tool():
    assert json.loads(FIXTURE.read_text(encoding="utf-8"))["tool"] == TOOL_NAME


def test_result_carries_method_reference_and_version():
    out = mcp_tool(BASE)
    assert out["tool"] == TOOL_NAME
    assert set(OUTPUT_FIELDS) == set(out["result"])
    assert "Blevins" in out["source"]["method_reference"]
    assert "package_version" in out
    assert out["inputs"]["strouhal_number"] == 0.2
    assert out["lock_in_range_reduced_velocity"] == [4.0, 8.0]


def test_amplitude_is_not_evaluated_with_reason():
    out = mcp_tool(BASE)
    assert out["result"]["cross_flow_amplitude_a_over_d"] is None
    assert "#287" in out["not_evaluated"]["cross_flow_amplitude_a_over_d"]


def test_lock_in_bounds_are_inclusive():
    # Vr = U / (f_n D) = 2.0 / (1.0 * 0.5) = 4.0 and 4.0 / (1.0 * 0.5) = 8.0.
    low = mcp_tool({"current_m_s": 2.0, "outside_diameter_m": 0.5, "natural_frequency_hz": 1.0})
    high = mcp_tool({"current_m_s": 4.0, "outside_diameter_m": 0.5, "natural_frequency_hz": 1.0})
    assert low["result"]["reduced_velocity"] == 4.0 and low["result"]["lock_in"] is True
    assert high["result"]["reduced_velocity"] == 8.0 and high["result"]["lock_in"] is True


def test_zero_current_gives_zero_shedding_and_no_lock_in():
    out = mcp_tool({**BASE, "current_m_s": 0.0})["result"]
    assert out["shedding_frequency_hz"] == 0.0
    assert out["lock_in"] is False


def test_every_schema_field_states_units():
    for name, spec in INPUT_SCHEMA["properties"].items():
        assert "[" in spec["description"] and "]" in spec["description"], name


@pytest.mark.parametrize(
    "change, field",
    [
        ({"current_m_s": -0.1}, "current_m_s"),
        ({"current_m_s": 5.1}, "current_m_s"),
        ({"outside_diameter_m": 0}, "outside_diameter_m"),
        ({"outside_diameter_m": -0.5}, "outside_diameter_m"),
        ({"outside_diameter_m": 5.1}, "outside_diameter_m"),
        ({"natural_frequency_hz": 0}, "natural_frequency_hz"),
        ({"natural_frequency_hz": -1}, "natural_frequency_hz"),
        ({"strouhal_number": 0.04}, "strouhal_number"),
        ({"strouhal_number": 0.51}, "strouhal_number"),
        ({"current_m_s": float("nan")}, "current_m_s"),
        ({"current_m_s": float("inf")}, "current_m_s"),
        ({"natural_frequency_hz": True}, "natural_frequency_hz"),
        ({"outside_diameter_m": "0.5"}, "outside_diameter_m"),
        ({"stability_parameter_ks": 1.0}, "stability_parameter_ks"),
    ],
)
def test_out_of_range_input_is_refused_with_field_name(change, field):
    with pytest.raises(ToolInputError) as err:
        mcp_tool({**BASE, **change})
    assert err.value.field == field


def test_missing_required_input_is_refused():
    payload = dict(BASE)
    del payload["natural_frequency_hz"]
    with pytest.raises(ToolInputError) as err:
        mcp_tool(payload)
    assert err.value.field == "natural_frequency_hz"


def test_non_object_payload_is_refused():
    with pytest.raises(ToolInputError) as err:
        mcp_tool([1.0, 0.5])
    assert err.value.field == "payload"


def test_viv_source_identifies_the_paired_implementation():
    out = mcp_tool({"current_m_s": 2.0, "outside_diameter_m": 0.5, "natural_frequency_hz": 1.0})
    assert out["source"]["address"] == (
        "https://github.com/vamseeachanta/digitalmodel/blob/"
        "bbcc38728f33ef1da278bd6e321013fccde2c21d/src/digitalmodel/subsea/viv_analysis/riser.py"
    )
    assert "digitalmodel.subsea.viv_analysis.riser" in out["function"]
    assert "riser_viv.py" not in out["source"]["method_reference"]
    assert out["result"]["shedding_frequency_hz"] == pytest.approx(0.8)
