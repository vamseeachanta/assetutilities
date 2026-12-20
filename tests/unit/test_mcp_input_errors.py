"""Numeric refusals exposed to callers include the field, limit and input."""

import math

import pytest

from assetutilities.calculations import (
    casing_pipe_mcp,
    lifecycle_cost_mcp,
    riser_viv_mcp,
)
from assetutilities.constants import seawater_mcp
from assetutilities.units import unit_convert_mcp


@pytest.mark.parametrize(
    "tool,inputs,field,bad",
    [
        (
            casing_pipe_mcp,
            {"outside_diameter_in": 10, "yield_strength_psi": 80000},
            "wall_thickness_in",
            math.inf,
        ),
        (
            casing_pipe_mcp,
            {"outside_diameter_in": 10, "yield_strength_psi": 80000},
            "wall_thickness_in",
            -1,
        ),
        (
            riser_viv_mcp,
            {"current_m_s": 1, "outside_diameter_m": 1},
            "natural_frequency_hz",
            math.nan,
        ),
        (riser_viv_mcp, {"current_m_s": 1, "outside_diameter_m": 1}, "natural_frequency_hz", -1),
        (lifecycle_cost_mcp, {"costs": [10], "life_years": 2}, "discount_rate", -math.inf),
        (lifecycle_cost_mcp, {"costs": [10], "discount_rate": 0}, "life_years", math.inf),
        (lifecycle_cost_mcp, {"life_years": 2, "discount_rate": 0}, "costs", math.nan),
        (seawater_mcp, {"temperature_c": 10}, "salinity_g_per_kg", math.inf),
        (unit_convert_mcp, {"from_unit": "m", "to_unit": "ft"}, "value", math.nan),
        (unit_convert_mcp, {"from_unit": "K", "to_unit": "degC"}, "value", -1),
    ],
)
def test_refusal(tool, inputs, field, bad):
    inputs[field] = [bad] if field == "costs" else bad
    with pytest.raises(tool.ToolInputError) as exc:
        tool.mcp_tool(inputs)
    message = str(exc.value)
    assert field in message and str(bad) in message and "must" in message
