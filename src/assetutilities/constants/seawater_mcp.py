"""MCP adapter for ``seawater_properties`` (#285).

JSON in, JSON out wrapper around the functions in
:mod:`assetutilities.constants.seawater`. Inputs are checked against
:data:`INPUT_SCHEMA`; out-of-range input is refused with the field name and is
never clipped. No data is bundled.

Method, stated here and in every result:

- Density: UNESCO 1980 one-atmosphere equation of state (EOS-80), Fofonoff and
  Millard (1983), UNESCO Technical Paper in Marine Science 44, at 0 dbar.
- Dynamic viscosity: Sharqawy, Lienhard and Zubair (2010), Desalination and
  Water Treatment 16, 354-380, Eqs. (22) and (23), stated accuracy 1.5 %.
- Kinematic viscosity: dynamic viscosity divided by the EOS-80 density.

Check: at 15 degC and 35 g/kg the kinematic viscosity is 1.189112e-6 m2/s against
the ITTC 7.5-02-01-03 (2011) Table 4 value 1.1889e-6 m2/s (+0.0178 %).
"""

from __future__ import annotations

import math
from importlib import metadata
from typing import Any

from .seawater import (
    REFERENCE_SALINITY_PER_SP,
    SALINITY_RANGE_PPT,
    TEMPERATURE_RANGE_C,
    seawater_density,
    seawater_dynamic_viscosity,
    seawater_kinematic_viscosity,
)

TOOL_NAME = "seawater_properties"
TOOL_VERSION = "1.0.0"
FUNCTION = (
    "assetutilities.constants.seawater.seawater_density, "
    "seawater_dynamic_viscosity, seawater_kinematic_viscosity"
)
FUNCTION_ADDRESS = (
    "https://github.com/vamseeachanta/assetutilities/blob/main/"
    "src/assetutilities/constants/seawater.py"
)

# Accepted input ranges: the validity range stated in seawater.py for EOS-80
# at the surface. These are tool limits, not data values.
MIN_TEMPERATURE_C, MAX_TEMPERATURE_C = TEMPERATURE_RANGE_C
MIN_SALINITY_G_PER_KG, MAX_SALINITY_G_PER_KG = SALINITY_RANGE_PPT

# Stated tolerance of each output against its reference.
DENSITY_TOLERANCE = (
    "0.06 kg/m3 against ITTC 7.5-02-01-03 Table 4 at 1025.8944 kg/m3, "
    "15 degC and 35 g/kg"
)
VISCOSITY_TOLERANCE = "1.5 % (stated accuracy of Sharqawy et al. 2010, Eq. 22)"

INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "type": "object",
    "additionalProperties": False,
    "required": ["temperature_c", "salinity_g_per_kg"],
    "properties": {
        "temperature_c": {
            "type": "number",
            "minimum": MIN_TEMPERATURE_C,
            "maximum": MAX_TEMPERATURE_C,
            "description": "Water temperature [degC], 0 to 40",
        },
        "salinity_g_per_kg": {
            "type": "number",
            "minimum": MIN_SALINITY_G_PER_KG,
            "maximum": MAX_SALINITY_G_PER_KG,
            "description": "Reference salinity [g/kg], 0 to 42; open ocean is about 35",
        },
    },
}

OUTPUT_FIELDS = (
    "density_kg_m3",
    "dynamic_viscosity_pa_s",
    "kinematic_viscosity_m2_s",
)


class ToolInputError(ValueError):
    """The payload is refused; ``field`` names the offending input."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


def _number(payload: dict, key: str) -> float:
    value = payload[key]
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
    ):
        raise ToolInputError(key, f"must be a finite number, got {value!r}")
    return float(value)


def _validate(payload: Any) -> dict[str, float]:
    if not isinstance(payload, dict):
        raise ToolInputError("payload", "must be a JSON object")
    for key in payload:
        if key not in INPUT_SCHEMA["properties"]:
            raise ToolInputError(str(key), "is not an input of this tool")
    inputs: dict[str, float] = {}
    for key in INPUT_SCHEMA["required"]:
        if key not in payload:
            raise ToolInputError(key, "is required")
        value = _number(payload, key)
        spec = INPUT_SCHEMA["properties"][key]
        if value < spec["minimum"]:
            raise ToolInputError(key, f"must be at least {spec['minimum']:g}, got {value!r}")
        if value > spec["maximum"]:
            raise ToolInputError(key, f"must be at most {spec['maximum']:g}, got {value!r}")
        inputs[key] = value
    return inputs


def _package_version() -> str | None:
    try:
        return metadata.version("assetutilities")
    except metadata.PackageNotFoundError:
        return None


def mcp_tool(payload: dict) -> dict:
    """Return surface density and viscosity of seawater as JSON.

    Raises :class:`ToolInputError` naming the field when the payload is refused.

    The payload and result are JSON objects, not numbers: every input field
    carries its unit in its name and in :data:`INPUT_SCHEMA` (temperature in
    degC, salinity in g/kg), and the result states the unit of each output
    (kg/m3, Pa s, m2/s).

    Reference: the method section of this module's docstring (UNESCO 1980
    EOS-80 density, Fofonoff and Millard (1983); Sharqawy, Lienhard and
    Zubair (2010) Eqs. (22) and (23) viscosity).
    """
    inputs = _validate(payload)
    t = inputs["temperature_c"]
    s = inputs["salinity_g_per_kg"]
    sp = s / REFERENCE_SALINITY_PER_SP

    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "package_version": _package_version(),
        "function": FUNCTION,
        "inputs": inputs,
        "result": {
            "density_kg_m3": seawater_density(t, sp),
            "dynamic_viscosity_pa_s": seawater_dynamic_viscosity(t, s),
            "kinematic_viscosity_m2_s": seawater_kinematic_viscosity(t, sp),
        },
        "units": {
            "density_kg_m3": "kg/m3",
            "dynamic_viscosity_pa_s": "Pa s",
            "kinematic_viscosity_m2_s": "m2/s",
        },
        "method": {
            "density": "UNESCO 1980 EOS-80 at 0 dbar, TEOS-10 SP = SR × 35 / 35.16504",
            "dynamic_viscosity": (
                "Sharqawy et al. (2010) Eq. (22): mu_w (1 + A S + B S^2), "
                "pure water mu_w from Eq. (23), S in kg/kg, t in degC"
            ),
            "kinematic_viscosity": "dynamic viscosity / EOS-80 density",
            "pressure": "surface (0 dbar); no pressure correction",
        },
        "tolerance": {
            "density_kg_m3": DENSITY_TOLERANCE,
            "dynamic_viscosity_pa_s": VISCOSITY_TOLERANCE,
            "kinematic_viscosity_m2_s": (
                "Derived from dynamic viscosity and density, with uncertainty from both"
            ),
        },
        "source": {
            "address": FUNCTION_ADDRESS,
            "method_reference": (
                "Fofonoff and Millard (1983), UNESCO Technical Papers in Marine "
                "Science 44 (EOS-80); Sharqawy, Lienhard and Zubair (2010), "
                "Desalination and Water Treatment 16, 354-380, Eqs. (22) and (23); "
                "checked against ITTC 7.5-02-01-03 (2011)"
            ),
            "data": "none bundled",
            "licence": "MIT (code)",
        },
    }
