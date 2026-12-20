"""A rejected value one float beyond a tool limit must be distinguishable."""

import math

import pytest

from assetutilities.calculations import (
    casing_pipe_mcp,
    lifecycle_cost_mcp,
    riser_viv_mcp,
)
from assetutilities.constants import seawater_mcp


@pytest.mark.parametrize(
    "tool,payload,field,limit",
    [
        (
            casing_pipe_mcp,
            dict(outside_diameter_in=10, wall_thickness_in=1, yield_strength_psi=80000),
            "temperature_f",
            400,
        ),
        (
            riser_viv_mcp,
            dict(outside_diameter_m=1, natural_frequency_hz=1),
            "current_m_s",
            5,
        ),
        (lifecycle_cost_mcp, dict(costs=[1], life_years=1), "discount_rate", 1),
        (seawater_mcp, dict(salinity_g_per_kg=35), "temperature_c", 40),
    ],
)
def test_closed_upper_limit(tool, payload, field, limit):
    for value in (math.nextafter(limit, 0), limit):
        assert tool.mcp_tool({**payload, field: value})["inputs"][field] == value
    high = math.nextafter(limit, math.inf)
    with pytest.raises(tool.ToolInputError) as exc:
        tool.mcp_tool({**payload, field: high})
    assert str(high) in str(exc.value)


@pytest.mark.parametrize(
    "module,sample",
    [
        (
            casing_pipe_mcp,
            dict(
                outside_diameter_in=10,
                wall_thickness_in=0.25,
                yield_strength_psi=80000,
                temperature_f=70,
            ),
        ),
        (
            riser_viv_mcp,
            dict(
                outside_diameter_m=1,
                natural_frequency_hz=1,
                current_m_s=1,
                strouhal_number=0.2,
            ),
        ),
        (
            lifecycle_cost_mcp,
            dict(costs=[1], outputs=[1], life_years=1, discount_rate=0),
        ),
        (seawater_mcp, dict(temperature_c=15, salinity_g_per_kg=35)),
    ],
)
def test_each_declared_numeric_bound(module, sample):
    # Compare in the input unit before evaluating the physical model.
    for key, field in module.INPUT_SCHEMA["properties"].items():
        spec = field.get("items", field)
        for bound, allowed in [
            ("minimum", (False, True, True)),
            ("maximum", (True, True, False)),
            ("exclusiveMinimum", (False, False, True)),
        ]:
            if bound not in spec:
                continue
            x = spec[bound]
            step = 1 if spec["type"] == "integer" else math.ulp(x)
            for value, valid in zip((x - step, x, x + step), allowed):
                arg = [value] if "items" in field else value
                payload = {**sample, key: arg}
                if valid:
                    assert module._validate(payload)[key] == arg
                else:
                    with pytest.raises(module.ToolInputError) as exc:
                        module._validate(payload)
                    assert key in str(exc.value) and str(value) in str(exc.value)
