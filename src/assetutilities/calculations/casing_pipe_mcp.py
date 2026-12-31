"""MCP adapter for ``casing_rating`` (#284).

JSON in, JSON out wrapper around
:func:`assetutilities.calculations.casing_pipe.rate_casing_pipe`. Inputs are
checked against :data:`INPUT_SCHEMA`; out-of-range input is refused with the
field name and is never clipped. No grade table is bundled: the caller gives
the specified minimum yield strength.

Method, stated here and in every result:

- Burst: Barlow equation with 87.5 % of nominal wall,
  ``0.875 * 2 * Yp * t / D`` (API TR 5C3 / ISO TR 10400 internal yield).
- Collapse: the API 5C3 four-regime equations (yield strength, plastic,
  transitional, elastic). The factors A, B, C, F, G and the D/t regime
  boundaries are the API empirical functions of Yp, see
  :func:`~assetutilities.calculations.casing_pipe.collapse_factors`.
- Pipe-body yield: ``Yp * pi / 4 * (D**2 - d**2)``.
- Temperature: the assumed factor for burst and pipe-body yield is 1.0 through
  200 degF, then decreases by 0.03 per 100 degF. Verify this assumption against
  material-specific strength data at service temperature. Collapse is not
  derated. Values are not rounded to API table precision.
"""

from __future__ import annotations

import math
from importlib import metadata
from typing import Any

from .casing_pipe import (
    MAX_TEMPERATURE_F,
    MAX_YIELD_PSI,
    MIN_YIELD_PSI,
    CasingPipeProperties,
    collapse_factors,
    collapse_regime,
    rate_casing_pipe,
)

TOOL_NAME = "casing_rating"
TOOL_VERSION = "1.0.0"
FUNCTION = "assetutilities.calculations.casing_pipe.rate_casing_pipe"
FUNCTION_ADDRESS = (
    "https://github.com/vamseeachanta/assetutilities/blob/main/"
    "src/assetutilities/calculations/casing_pipe.py"
)

# Accepted input ranges. These are tool limits, not data values.
# Yield strength spans the specified minimum yield of API 5CT grades H40
# (40,000 psi) to Q125 (125,000 psi); the collapse-factor equations are used
# for grades in that span.
MIN_OD_IN = 1.0
MAX_OD_IN = 30.0
# Above 400 degF the derating factor would be extrapolated past its last point.
MIN_TEMPERATURE_F = 0.0
DEFAULT_TEMPERATURE_F = 70.0

INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "type": "object",
    "additionalProperties": False,
    "required": ["outside_diameter_in", "wall_thickness_in", "yield_strength_psi"],
    "properties": {
        "outside_diameter_in": {
            "type": "number",
            "minimum": MIN_OD_IN,
            "maximum": MAX_OD_IN,
            "description": "Nominal outside diameter D [in]",
        },
        "wall_thickness_in": {
            "type": "number",
            "exclusiveMinimum": 0,
            "description": (
                "Nominal wall thickness t [in]; must be less than half the "
                "outside diameter"
            ),
        },
        "yield_strength_psi": {
            "type": "number",
            "minimum": MIN_YIELD_PSI,
            "maximum": MAX_YIELD_PSI,
            "description": (
                "Specified minimum yield strength Yp [psi], from the caller's "
                "grade table (e.g. 80000 for an 80 ksi grade)"
            ),
        },
        "temperature_f": {
            "type": "number",
            "minimum": MIN_TEMPERATURE_F,
            "maximum": MAX_TEMPERATURE_F,
            "default": DEFAULT_TEMPERATURE_F,
            "description": "Service temperature [degF] for derating; default 70",
        },
    },
}

OUTPUT_FIELDS = (
    "burst_psi",
    "collapse_psi",
    "collapse_regime",
    "pipe_body_yield_lbf",
    "derating_factor",
    "d_over_t",
)


class ToolInputError(ValueError):
    """The payload is refused; ``field`` names the offending input."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number(payload: dict, key: str) -> float:
    value = payload[key]
    if not _is_number(value) or not math.isfinite(value):
        raise ToolInputError(key, f"must be a finite number, got {value!r}")
    return float(value)


def _in_range(key: str, value: float) -> None:
    spec = INPUT_SCHEMA["properties"][key]
    low, high = spec.get("minimum"), spec.get("maximum")
    if low is not None and value < low:
        raise ToolInputError(key, f"must be at least {low:g}, got {value!r}")
    if high is not None and value > high:
        raise ToolInputError(key, f"must be at most {high:g}, got {value!r}")
    if "exclusiveMinimum" in spec and value <= spec["exclusiveMinimum"]:
        raise ToolInputError(key, f"must be greater than {spec['exclusiveMinimum']:g}, got {value!r}")


def _validate(payload: Any) -> dict[str, float]:
    if not isinstance(payload, dict):
        raise ToolInputError("payload", "must be a JSON object")
    allowed = set(INPUT_SCHEMA["properties"])
    for key in payload:
        if key not in allowed:
            raise ToolInputError(str(key), "is not an input of this tool")
    for key in INPUT_SCHEMA["required"]:
        if key not in payload:
            raise ToolInputError(key, "is required")

    inputs = {key: _number(payload, key) for key in INPUT_SCHEMA["required"]}
    inputs["temperature_f"] = (
        _number(payload, "temperature_f")
        if "temperature_f" in payload
        else DEFAULT_TEMPERATURE_F
    )
    for key, value in inputs.items():
        _in_range(key, value)
    if inputs["wall_thickness_in"] >= inputs["outside_diameter_in"] / 2.0:
        raise ToolInputError(
            "wall_thickness_in", "must be less than half of outside_diameter_in"
        )
    return inputs


def _package_version() -> str | None:
    try:
        return metadata.version("assetutilities")
    except metadata.PackageNotFoundError:
        return None


def mcp_tool(payload: dict) -> dict:
    """Return burst, collapse (with regime) and pipe-body yield of one pipe as JSON.

    Raises :class:`ToolInputError` naming the field when the payload is refused.

    The payload and result are JSON objects, not numbers: every input field
    carries its unit in its name and in :data:`INPUT_SCHEMA` (diameter and
    wall in inches, yield strength in psi, temperature in degF), and the
    result states the unit of each output.

    Reference: the method section of this module's docstring (API TR 5C3 /
    ISO TR 10400 burst and collapse, pipe-body yield, and assumed temperature
    derating requiring material-specific verification).
    """
    inputs = _validate(payload)
    pipe = CasingPipeProperties(
        od_in=inputs["outside_diameter_in"],
        wall_thickness_in=inputs["wall_thickness_in"],
        yield_strength_psi=inputs["yield_strength_psi"],
    )
    ratings = rate_casing_pipe(pipe, temperature_f=inputs["temperature_f"])
    factors = collapse_factors(pipe.yield_strength_psi)

    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "package_version": _package_version(),
        "function": FUNCTION,
        "inputs": inputs,
        "result": {
            "burst_psi": ratings.burst_psi,
            "collapse_psi": ratings.collapse_psi,
            "collapse_regime": collapse_regime(pipe),
            "pipe_body_yield_lbf": ratings.tensile_yield_lbf,
            "derating_factor": ratings.derating_factor,
            "d_over_t": pipe.dt_ratio,
        },
        "collapse_regime_boundaries_d_over_t": {
            "yield_plastic": factors.dt_yield_plastic,
            "plastic_transitional": factors.dt_plastic_transitional,
            "transitional_elastic": factors.dt_transitional_elastic,
        },
        "units": {
            "burst_psi": "psi",
            "collapse_psi": "psi",
            "collapse_regime": "one of yield, plastic, transitional, elastic",
            "pipe_body_yield_lbf": "lbf",
            "derating_factor": "dimensionless",
            "d_over_t": "dimensionless",
        },
        "method": {
            "burst": "0.875 * 2 * Yp * t / D (Barlow, 87.5 % of nominal wall)",
            "collapse": (
                "API 5C3 four-regime collapse equations; factors A, B, C, F, G "
                "and D/t boundaries from the API empirical functions of Yp; "
                "not derated for temperature"
            ),
            "pipe_body_yield": "Yp * pi / 4 * (D**2 - d**2)",
            "temperature_derating": (
                "Assumed factor for burst and pipe-body yield is 1.0 through "
                "200 degF, then decreases by 0.03 per 100 degF. Material-specific "
                "verification at service temperature is required."
            ),
            "rounding": "none; API tables round pressures to 10 psi",
        },
        "source": {
            "address": FUNCTION_ADDRESS,
            "method_reference": (
                "API TR 5C3 (2008) / ISO TR 10400 (2007); API Bull 5C3 "
                "collapse equations"
            ),
            "data": "none; the caller supplies the yield strength",
            "licence": "MIT (code)",
        },
    }
