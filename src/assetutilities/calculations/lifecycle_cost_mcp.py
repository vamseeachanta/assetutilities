"""MCP adapter for ``lifecycle_cost`` (#288).

JSON in, JSON out wrapper around the discounted-cost functions of
:mod:`assetutilities.calculations.lifecycle_cost`: present value of a cost
stream, levelised cost per unit of output and annual equivalent cost. Inputs
are checked against :data:`INPUT_SCHEMA`; out-of-range input is refused with
the field name and is never clipped. No data are bundled.

Method, stated here and in every result:

- Present value ``NPV = sum(C_t / (1 + r)**t)`` for ``t = 0 .. N-1``: the
  first element of each stream is year 0 and is not discounted,
  :func:`~assetutilities.calculations.lifecycle_cost.net_present_value`.
- Levelised cost ``LC = sum(C_t / (1 + r)**t) / sum(Q_t / (1 + r)**t)``,
  :func:`~assetutilities.calculations.lifecycle_cost.levelized_cost`.
- Annual equivalent cost ``AEC = NPV * r / (1 - (1 + r)**-n)`` (capital
  recovery factor), and ``NPV / n`` at ``r = 0``: ``n`` equal payments at the
  end of years 1 to ``n`` with the same present value,
  :func:`~assetutilities.calculations.lifecycle_cost.annual_equivalent_cost`.

The module header names ISO 15663-2:2001 (BS ISO 15663-2:2001) as its basis;
its clause text has not been checked against a licensed copy, so the tool
cites the formulas as standard discounted cash flow.
"""

from __future__ import annotations

import math
from importlib import metadata
from typing import Any

from .lifecycle_cost import (
    annual_equivalent_cost,
    levelized_cost,
    net_present_value,
)

TOOL_NAME = "lifecycle_cost"
TOOL_VERSION = "1.0.0"
FUNCTION = (
    "assetutilities.calculations.lifecycle_cost."
    "net_present_value, levelized_cost, annual_equivalent_cost"
)
FUNCTION_ADDRESS = (
    "https://github.com/vamseeachanta/assetutilities/blob/main/"
    "src/assetutilities/calculations/lifecycle_cost.py"
)

# Accepted input ranges. These are tool limits, not data values.
MAX_YEARS = 200
MAX_DISCOUNT_RATE = 1.0
MAX_ABS_VALUE = 1.0e15

INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "type": "object",
    "additionalProperties": False,
    "required": ["costs", "discount_rate", "life_years"],
    "properties": {
        "costs": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_YEARS,
            "items": {
                "type": "number",
                "minimum": -MAX_ABS_VALUE,
                "maximum": MAX_ABS_VALUE,
            },
            "description": (
                "Cost incurred in each year [currency per year], year 0 first; "
                "year 0 is not discounted. A negative entry is a receipt, such "
                "as a residual value"
            ),
        },
        "outputs": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_YEARS,
            "items": {"type": "number", "minimum": 0.0, "maximum": MAX_ABS_VALUE},
            "description": (
                "Output delivered in each year [units of output per year], "
                "same length as costs, year 0 first. Optional: without it the "
                "levelised cost is not evaluated"
            ),
        },
        "discount_rate": {
            "type": "number",
            "exclusiveMinimum": -1.0,
            "maximum": MAX_DISCOUNT_RATE,
            "description": (
                "Discount rate r [fraction per year], e.g. 0.08 for 8 % a year; "
                "above -1"
            ),
        },
        "life_years": {
            "type": "integer",
            "minimum": 1,
            "maximum": MAX_YEARS,
            "description": (
                "Service life n over which the annual equivalent cost is spread "
                "[years, whole number]"
            ),
        },
    },
}

OUTPUT_FIELDS = (
    "npv_of_costs",
    "levelized_cost",
    "annual_equivalent_cost",
)


class ToolInputError(ValueError):
    """The payload is refused; ``field`` names the offending input."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _range_error(field: str, value: float, spec: dict) -> str | None:
    if "minimum" in spec and value < spec["minimum"]:
        return f"must be at least {spec['minimum']:g}, got {value!r}"
    if "maximum" in spec and value > spec["maximum"]:
        return f"must be at most {spec['maximum']:g}, got {value!r}"
    if "exclusiveMinimum" in spec and value <= spec["exclusiveMinimum"]:
        return f"must be greater than {spec['exclusiveMinimum']:g}, got {value!r}"
    return None


def _stream(payload: dict, key: str) -> list[float]:
    spec = INPUT_SCHEMA["properties"][key]
    values = payload[key]
    if not isinstance(values, list):
        raise ToolInputError(key, "must be a list of numbers")
    if not spec["minItems"] <= len(values) <= spec["maxItems"]:
        raise ToolInputError(
            key,
            f"must hold {spec['minItems']} to {spec['maxItems']} values, "
            f"got {len(values)}",
        )
    out = []
    for index, value in enumerate(values):
        field = f"{key}[{index}]"
        if not _is_number(value):
            raise ToolInputError(field, f"must be a finite number, got {value!r}")
        problem = _range_error(field, float(value), spec["items"])
        if problem:
            raise ToolInputError(field, problem)
        out.append(float(value))
    return out


def _validate(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ToolInputError("payload", "must be a JSON object")
    allowed = set(INPUT_SCHEMA["properties"])
    for key in payload:
        if key not in allowed:
            raise ToolInputError(str(key), "is not an input of this tool")
    for key in INPUT_SCHEMA["required"]:
        if key not in payload:
            raise ToolInputError(key, "is required")

    inputs: dict[str, Any] = {"costs": _stream(payload, "costs")}
    if "outputs" in payload:
        inputs["outputs"] = _stream(payload, "outputs")
        if len(inputs["outputs"]) != len(inputs["costs"]):
            raise ToolInputError(
                "outputs",
                f"must have the same length as costs ({len(inputs['costs'])}), "
                f"got {len(inputs['outputs'])}",
            )

    rate = payload["discount_rate"]
    if not _is_number(rate):
        raise ToolInputError("discount_rate", f"must be a finite number, got {rate!r}")
    problem = _range_error(
        "discount_rate", float(rate), INPUT_SCHEMA["properties"]["discount_rate"]
    )
    if problem:
        raise ToolInputError("discount_rate", problem)
    inputs["discount_rate"] = float(rate)

    life = payload["life_years"]
    if isinstance(life, bool) or not isinstance(life, int):
        raise ToolInputError("life_years", f"must be a whole number of years, got {life!r}")
    problem = _range_error("life_years", life, INPUT_SCHEMA["properties"]["life_years"])
    if problem:
        raise ToolInputError("life_years", problem)
    inputs["life_years"] = life
    return inputs


def _package_version() -> str | None:
    try:
        return metadata.version("assetutilities")
    except metadata.PackageNotFoundError:
        return None


def mcp_tool(payload: dict) -> dict:
    """Return the NPV, levelised cost and annual equivalent cost of a cost stream.

    Raises :class:`ToolInputError` naming the field when the payload is refused.

    The payload and result are JSON objects, not numbers: :data:`INPUT_SCHEMA`
    states the unit of every input (costs in currency per year, outputs in
    units of output per year, discount rate as a fraction per year, life in
    years), and the result states the unit of each output.

    Reference: standard discounted cash flow as set out in the method section
    of this module's docstring; the module header names ISO 15663-2:2001,
    whose clause text has not been checked.
    """
    inputs = _validate(payload)
    costs = inputs["costs"]
    rate = inputs["discount_rate"]

    not_evaluated: dict[str, str] = {}
    lc = None
    try:
        npv = net_present_value(costs, rate)
        aec = annual_equivalent_cost(npv, rate, inputs["life_years"])
        if "outputs" in inputs:
            try:
                lc = levelized_cost(costs, inputs["outputs"], rate)
            except ValueError as exc:  # zero discounted output
                if str(exc).startswith("discount_rate"):
                    raise  # float range, reported below
                raise ToolInputError("outputs", str(exc)) from exc
        else:
            not_evaluated["levelized_cost"] = "outputs not given"
    except ToolInputError:
        raise
    except ValueError as exc:
        # The library refuses a discount factor outside the float range (#372).
        if not str(exc).startswith("discount_rate"):
            raise
        raise ToolInputError("discount_rate", str(exc)) from exc
    except ArithmeticError as exc:
        # A rate near -1 over many years drives (1 + r)**t outside double range.
        raise ToolInputError(
            "discount_rate",
            "with this many years the discount factor (1 + r)**t leaves the "
            f"floating-point range ({type(exc).__name__})",
        ) from exc
    for name, value in (
        ("npv_of_costs", npv),
        ("annual_equivalent_cost", aec),
        ("levelized_cost", lc),
    ):
        if value is not None and not math.isfinite(value):
            raise ToolInputError(
                "discount_rate",
                f"with this many years {name} is not a finite number",
            )

    result = {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "package_version": _package_version(),
        "function": FUNCTION,
        "inputs": inputs,
        "result": {
            "npv_of_costs": npv,
            "levelized_cost": lc,
            "annual_equivalent_cost": aec,
        },
        "units": {
            "npv_of_costs": "currency of the costs, at year 0",
            "levelized_cost": "currency per unit of output",
            "annual_equivalent_cost": "currency per year, years 1 to n",
        },
        "method": {
            "timing": (
                "Each stream starts at year 0, which is not discounted; element "
                "t is discounted by (1 + r)**t"
            ),
            "npv_of_costs": "NPV = sum(C_t / (1 + r)**t), t = 0 .. N-1",
            "levelized_cost": ("LC = sum(C_t / (1 + r)**t) / sum(Q_t / (1 + r)**t)"),
            "annual_equivalent_cost": (
                "AEC = NPV * r / (1 - (1 + r)**-n), or NPV / n at r = 0: n equal "
                "payments at the end of years 1 to n with the same present value"
            ),
            "scope": (
                "Constant discount rate; no inflation, tax or escalation; the "
                "costs are taken in one currency and one price basis"
            ),
        },
        "source": {
            "address": FUNCTION_ADDRESS,
            "method_reference": (
                "Standard discounted cash flow and the capital recovery factor. "
                "The module header names ISO 15663-2:2001 (BS ISO 15663-2:2001); "
                "its clause text has not been checked against a licensed copy"
            ),
            "data": "none; the caller supplies the cost and output streams",
            "licence": "MIT (code)",
        },
    }
    if not_evaluated:
        result["not_evaluated"] = not_evaluated
    return result
