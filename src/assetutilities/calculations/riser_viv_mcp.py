"""MCP adapter for ``riser_viv_screen`` (#287).

JSON in, JSON out wrapper around the vortex-shedding screen of
:mod:`digitalmodel.subsea.viv_analysis.riser`: Strouhal shedding frequency,
reduced velocity and the lock-in check. Inputs are checked against
:data:`INPUT_SCHEMA`; out-of-range input is refused with the field name and is
never clipped. No data are bundled.

Method, stated here and in every result:

- Shedding frequency ``f_s = St * U / D`` (Strouhal relation),
  :func:`~digitalmodel.subsea.viv_analysis.riser.strouhal_frequency`.
- Reduced velocity ``Vr = U / (f_n * D)``,
  :func:`~digitalmodel.subsea.viv_analysis.riser.reduced_velocity`.
- Lock-in when ``4 <= Vr <= 8`` (inclusive), the conventional range the
  module attributes to Blevins (1990),
  :func:`~digitalmodel.subsea.viv_analysis.riser.viv_lock_in`.

The cross-flow amplitude A/D is not returned. The library function
``viv_amplitude_response`` attributes its peak value
``1.29 / (1 + 0.21 * Ks**1.29)`` to "Vandiver 1993, Eq 9" and multiplies it by
a Gaussian envelope (centre Vr = 6, sigma 1.5) that carries no reference.
Neither could be traced to a published source for #287, so the tool reports
the amplitude as not evaluated rather than publish it.
"""

from __future__ import annotations

import math
from importlib import metadata
from typing import Any

TOOL_NAME = "riser_viv_screen"
TOOL_VERSION = "1.0.0"
FUNCTION = (
    "digitalmodel.subsea.viv_analysis.riser."
    "strouhal_frequency, reduced_velocity, viv_lock_in"
)
FUNCTION_ADDRESS = (
    "https://github.com/vamseeachanta/digitalmodel/blob/bbcc38728f33ef1da278bd6e321013fccde2c21d/"
    "src/digitalmodel/subsea/viv_analysis/riser.py"
)

# Accepted input ranges. These are tool limits, not data values.
MAX_CURRENT_M_S = 5.0
MAX_OUTSIDE_DIAMETER_M = 5.0
MAX_NATURAL_FREQUENCY_HZ = 100.0
MIN_STROUHAL = 0.05
MAX_STROUHAL = 0.5
DEFAULT_STROUHAL = 0.2

INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "type": "object",
    "additionalProperties": False,
    "required": ["current_m_s", "outside_diameter_m", "natural_frequency_hz"],
    "properties": {
        "current_m_s": {
            "type": "number",
            "minimum": 0.0,
            "maximum": MAX_CURRENT_M_S,
            "description": "Current speed normal to the riser U [m/s]",
        },
        "outside_diameter_m": {
            "type": "number",
            "exclusiveMinimum": 0.0,
            "maximum": MAX_OUTSIDE_DIAMETER_M,
            "description": (
                "Hydrodynamic outside diameter D [m], including coating and "
                "buoyancy"
            ),
        },
        "natural_frequency_hz": {
            "type": "number",
            "exclusiveMinimum": 0.0,
            "maximum": MAX_NATURAL_FREQUENCY_HZ,
            "description": "Natural frequency f_n of the mode screened [Hz]",
        },
        "strouhal_number": {
            "type": "number",
            "minimum": MIN_STROUHAL,
            "maximum": MAX_STROUHAL,
            "default": DEFAULT_STROUHAL,
            "description": (
                "Strouhal number St [dimensionless]; default 0.2, the "
                "library's subcritical smooth-cylinder value"
            ),
        },
    },
}

OUTPUT_FIELDS = (
    "shedding_frequency_hz",
    "reduced_velocity",
    "lock_in",
    "frequency_ratio",
    "cross_flow_amplitude_a_over_d",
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


def _in_range(key: str, value: float) -> None:
    spec = INPUT_SCHEMA["properties"][key]
    low, high = spec.get("minimum"), spec.get("maximum")
    if low is not None and value < low:
        raise ToolInputError(key, f"must be at least {low:g}, got {value!r}")
    if high is not None and value > high:
        raise ToolInputError(key, f"must be at most {high:g}, got {value!r}")
    if "exclusiveMinimum" in spec and value <= spec["exclusiveMinimum"]:
        raise ToolInputError(
            key, f"must be greater than {spec['exclusiveMinimum']:g}, got {value!r}"
        )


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
    inputs["strouhal_number"] = (
        _number(payload, "strouhal_number")
        if "strouhal_number" in payload
        else DEFAULT_STROUHAL
    )
    for key, value in inputs.items():
        _in_range(key, value)
    return inputs


def _package_version() -> str | None:
    try:
        return metadata.version("assetutilities")
    except metadata.PackageNotFoundError:
        return None


def mcp_tool(payload: dict) -> dict:
    """Return shedding frequency, reduced velocity and lock-in of one riser mode.

    Raises :class:`ToolInputError` naming the field when the payload is refused.

    The payload and result are JSON objects, not numbers: every input field
    carries its unit in its name and in :data:`INPUT_SCHEMA` (current in m/s,
    diameter in m, natural frequency in Hz, Strouhal number dimensionless),
    and the result states the unit of each output.

    Reference: the method section of this module's docstring (Strouhal
    relation, reduced velocity, lock-in band attributed to Blevins (1990)).
    """
    from .riser_viv import (
        _VR_LOCK_IN_HIGH,
        _VR_LOCK_IN_LOW,
        reduced_velocity,
        strouhal_frequency,
        viv_lock_in,
    )

    inputs = _validate(payload)
    u = inputs["current_m_s"]
    d = inputs["outside_diameter_m"]
    f_n = inputs["natural_frequency_hz"]
    f_s = strouhal_frequency(u, d, inputs["strouhal_number"])
    vr = reduced_velocity(u, f_n, d)

    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "package_version": _package_version(),
        "function": FUNCTION,
        "inputs": inputs,
        "result": {
            "shedding_frequency_hz": f_s,
            "reduced_velocity": vr,
            "lock_in": viv_lock_in(vr),
            "frequency_ratio": f_s / f_n,
            "cross_flow_amplitude_a_over_d": None,
        },
        "lock_in_range_reduced_velocity": [_VR_LOCK_IN_LOW, _VR_LOCK_IN_HIGH],
        "not_evaluated": {
            "cross_flow_amplitude_a_over_d": (
                "The library amplitude correlation (peak 1.29 / (1 + 0.21 * "
                "Ks**1.29), attributed to Vandiver 1993 Eq. 9, with an "
                "unreferenced Gaussian envelope) has no traced published "
                "source; see assetutilities #287."
            ),
        },
        "units": {
            "shedding_frequency_hz": "Hz",
            "reduced_velocity": "dimensionless",
            "lock_in": "true when 4 <= Vr <= 8",
            "frequency_ratio": "dimensionless, f_s / f_n",
            "cross_flow_amplitude_a_over_d": "dimensionless; null, not evaluated",
        },
        "method": {
            "shedding_frequency": "f_s = St * U / D (Strouhal relation)",
            "reduced_velocity": "Vr = U / (f_n * D)",
            "lock_in": (
                "4 <= Vr <= 8, inclusive; conventional smooth-cylinder range "
                "attributed in the module to Blevins (1990)"
            ),
            "scope": (
                "Single-mode screen at one current speed; no in-line VIV, "
                "no mode participation, no sheared-current power-in region"
            ),
        },
        "source": {
            "address": FUNCTION_ADDRESS,
            "method_reference": (
                "Strouhal relation; Blevins, R.D. (1990) Flow-Induced "
                "Vibration, 2nd ed., lock-in range as cited in digitalmodel.subsea.viv_analysis.riser"
            ),
            "data": "none; the caller supplies current, diameter and frequency",
            "licence": "MIT (code)",
        },
    }
