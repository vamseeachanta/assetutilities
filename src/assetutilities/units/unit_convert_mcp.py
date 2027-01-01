"""MCP adapter for ``unit_convert`` (#286).

JSON in, JSON out wrapper around the shared pint registry
(:func:`assetutilities.units.registry.get_registry`). Input that cannot be
converted without a guess is refused with the field name.

Where pint and oilfield usage differ, this tool does the following:

- ``bbl`` and ``barrel`` are read as the 42 US gallon oil barrel. In pint they
  are the 31.5 gallon US liquid barrel.
- ``MBTU``, ``MBOE``, ``MSCF`` and similar are refused: M is a thousand in
  oilfield usage and a million in pint. ``MCF`` is defined as a thousand.
- ``MCF``, ``SCF`` and related units are energy equivalents at a fixed heat
  content, not volumes, so they do not convert to ``m**3``.
- Units with and without an angle (``Hz`` and ``rad/s``) are refused as a pair:
  pint treats the radian as 1, which would drop a factor of 2 pi.

``CUSTOM_UNITS`` holds the published source of each custom unit definition.
"""

from __future__ import annotations

import math
import re
from importlib import metadata
from typing import Any

import numpy as np
import pint

from ..calculations._checks import require_finite
from .registry import GAS_HEAT_CONTENT_BTU_PER_CF, get_registry

TOOL_NAME = "unit_convert"
TOOL_VERSION = "1.0.0"
FUNCTION = "assetutilities.units.registry.get_registry"
FUNCTION_ADDRESS = (
    "https://github.com/vamseeachanta/assetutilities/blob/main/"
    "src/assetutilities/units/registry.py"
)
MAX_UNIT_LENGTH = 64

_EIA_A4 = (
    "US EIA, Monthly Energy Review, September 2026, Table A4 (p. 231), dry gas "
    "production and total consumption, 2025 (preliminary): 1,036 Btu per cubic foot. "
    "https://www.eia.gov/totalenergy/data/monthly/pdf/mer_A_FULL.pdf"
)
_PREFIX = "Decimal multiple; no separate source. "

#: Custom unit -> (definition as coded in registry.py, published source).
CUSTOM_UNITS: dict[str, tuple[str, str]] = {
    "barrel_of_oil_equivalent": (
        "5.8e6 BTU",
        "26 U.S.C. 45K(d)(5): Btu content of 5.8 million. "
        "https://www.law.cornell.edu/uscode/text/26/45K",
    ),
    "thousand_cubic_feet": (f"{GAS_HEAT_CONTENT_BTU_PER_CF}e3 BTU", _EIA_A4),
    "standard_cubic_foot": (f"{GAS_HEAT_CONTENT_BTU_PER_CF} BTU", _EIA_A4),
    "MMCF": ("1000 MCF", _PREFIX + _EIA_A4),
    "BCF": ("1e6 MCF", _PREFIX + _EIA_A4),
    "TCF": ("1e9 MCF", _PREFIX + _EIA_A4),
    "MMBTU": ("1e6 BTU", "Decimal multiple of the BTU; no separate source."),
    "therm": (
        "1e5 BTU",
        "US EIA, Units and calculators explained: 1 therm = 100,000 Btu. "
        "https://www.eia.gov/energyexplained/units-and-calculators/",
    ),
    "tonne_of_oil_equivalent": (
        "3.968e7 BTU",
        "Rounded from 41.868 GJ (net calorific value of 41 868 kJ/kg), Eurostat, "
        "Glossary: Tonnes of oil equivalent (toe); the coded value is 0.008 % lower. "
        "https://ec.europa.eu/eurostat/statistics-explained/index.php"
        "?title=Glossary:Tonnes_of_oil_equivalent_(toe)",
    ),
}
_GAS_UNITS = {"thousand_cubic_feet", "standard_cubic_foot", "MMCF", "BCF", "TCF"}

# Spellings pint does not know, or reads differently from oilfield usage.
_ALIASES = {
    "bbl": "oil_barrel", "Bbl": "oil_barrel", "BBL": "oil_barrel",
    "barrel": "oil_barrel", "barrels": "oil_barrel",
    "boe": "BOE", "btu": "BTU", "MMBtu": "MMBTU", "MMbtu": "MMBTU",
    "scf": "SCF", "Mcf": "MCF", "Mscf": "MCF", "MMcf": "MMCF", "MMscf": "MMCF",
    "Bcf": "BCF", "Tcf": "TCF",
}  # fmt: skip
_AMBIGUOUS_MEGA = (
    "barrel", "barrel_of_oil_equivalent", "british_thermal_unit",
    "standard_cubic_foot", "thousand_cubic_feet",
)  # fmt: skip

_TOKEN = re.compile(
    r"\s*(?:(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<exp>(?:\*\*|\^)\s*-?\d(?:\.\d)?(?![\d.]))"
    r"|(?P<one>1(?![\d.]))|(?P<op>[*/()]))"
)

INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "type": "object",
    "additionalProperties": False,
    "required": ["value", "from_unit", "to_unit"],
    "properties": {
        "value": {
            "type": "number",
            "description": "Value to convert [from_unit]",
        },
        "from_unit": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_UNIT_LENGTH,
            "description": (
                "Unit of the value [unit string, case-sensitive], for example ksi, "
                "kip/ft**2, degF, BOE, MMBTU; bbl is the 42 US gallon oil barrel"
            ),
        },
        "to_unit": {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_UNIT_LENGTH,
            "description": "Unit of the result [unit string, case-sensitive]",
        },
    },
}


class ToolInputError(ValueError):
    """The payload is refused; ``field`` names the offending input."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


def _resolve_name(ureg: pint.UnitRegistry, field: str, token: str) -> str:
    """Return the unit name to hand to pint, or refuse an ambiguous one."""
    name = _ALIASES.get(token, token)
    try:
        canonical = ureg.get_name(name)
    except (pint.errors.PintError, AttributeError):
        canonical = ""
    if not canonical:
        raise ToolInputError(field, f"unknown unit '{token}' (names are case-sensitive)")
    if token.startswith("M") and canonical in {f"mega{u}" for u in _AMBIGUOUS_MEGA}:
        raise ToolInputError(
            field,
            f"'{token}' is ambiguous: M is a thousand in oilfield usage and a "
            "million in SI; write the factor into the value",
        )
    if canonical.endswith("barrel") and not canonical.endswith("_barrel"):
        raise ToolInputError(
            field, f"'{token}' is a multiple of the 31.5 gallon barrel; use oil_barrel"
        )
    return name


def _parse_unit(ureg: pint.UnitRegistry, field: str, text: Any) -> tuple[pint.Unit, bool]:
    """Parse a unit expression made only of names, * / ( ) and small exponents.

    Returns the unit and whether it was written as a compound of more than one
    unit name. A compound that cancels to a temperature, such as ``(K/m)*m``,
    is a temperature interval, never an absolute temperature.
    """
    if not isinstance(text, str) or not text.strip():
        raise ToolInputError(field, "must be a unit string")
    if len(text) > MAX_UNIT_LENGTH:
        raise ToolInputError(field, f"must be at most {MAX_UNIT_LENGTH} characters")
    text = text.strip()
    parts: list[str] = []
    names = []
    position, previous = 0, ""
    while position < len(text):
        match = _TOKEN.match(text, position)
        # A power of a power is evaluated as an integer tower: refuse it.
        if match is None or (match.lastgroup == "exp" and previous == "exp"):
            raise ToolInputError(
                field, "is not a unit expression; use names, *, /, ( ) and ** 0 to 9"
            )
        previous = match.lastgroup or ""
        token = match.group(previous)
        if previous == "name":
            names.append(len(parts))
            token = _resolve_name(ureg, field, token)
        parts.append(token)
        position = match.end()
    try:
        # Pint cancels factors before inferring intervals, e.g. (degC/m)*m.
        if len(names) > 1:
            for index in names:
                delta = "delta_" + ureg.get_name(parts[index])
                if delta in ureg._units:
                    parts[index] = delta
        unit = ureg.parse_units(" ".join(parts))
        # Force lazy resolution here so invalid compounds retain their field.
        _ = unit.dimensionality
        return unit, len(names) > 1
    except Exception as error:  # pint raises tokenizer, syntax and type errors here
        raise ToolInputError(field, f"cannot be read as a unit: {error}") from error


def _angle_power(ureg: pint.UnitRegistry, unit: pint.Unit) -> float:
    """Count radian factors, including powers from derived units such as sr."""
    _, root = ureg.get_root_units(unit, check_nonmult=False)
    return root._units.get("radian", 0)


def _custom_units(units: tuple[pint.Unit, ...]) -> list[str]:
    """Custom units in the expressions, also behind a prefix (kiloBOE)."""
    # Match canonical spellings only. MMCF is a unit in its own right,
    # and the US_ in US_therm is not a Pint prefix.
    names = {
        base
        for unit in units
        for name in unit._units
        for prefix, base, _ in unit._REGISTRY.parse_unit_name(name)
        if prefix + base == name
    }
    return [c for c in CUSTOM_UNITS if c in names]


def _notes(custom: list[str], units: tuple[pint.Unit, ...]) -> list[str]:
    notes = []
    names = {name for unit in units for name in unit._units}
    if "oil_barrel" in names:
        notes.append("Barrel is the 42 US gallon oil barrel.")
    if _GAS_UNITS & set(custom):
        notes.append(
            f"Gas units are energy equivalents at {GAS_HEAT_CONTENT_BTU_PER_CF:,} Btu per "
            "standard cubic foot, not volumes; use the heat content of the actual gas where it is known."
        )
    if "ton" in names:
        notes.append("ton is the US short ton (2,000 lb); metric_ton is 1,000 kg.")
    if "nanometer" in names:
        notes.append("nm is the nanometre; use nmi for the nautical mile.")
    return notes


def _package_version() -> str | None:
    try:
        return metadata.version("assetutilities")
    except metadata.PackageNotFoundError:
        return None


def mcp_tool(payload: dict) -> dict:
    """Convert a value between two units and return JSON.

    Raises :class:`ToolInputError` naming the field when the payload is refused.
    """
    if not isinstance(payload, dict):
        raise ToolInputError("payload", "must be a JSON object")
    for key in payload:
        if key not in INPUT_SCHEMA["properties"]:
            raise ToolInputError(str(key), "is not an input of this tool")
    for key in INPUT_SCHEMA["required"]:
        if key not in payload:
            raise ToolInputError(key, "is required")
    value = payload["value"]
    # Any finite real number is accepted, NumPy integer and float scalars
    # included. Booleans (#399), NumPy booleans, durations and dates (a
    # timedelta64 registers as an integer), None, NaN and infinity are refused
    # by the shared check, which names the field.
    try:
        value = require_finite("value", value)
    except OverflowError:
        raise ToolInputError("value", "must be a finite number in the float range") from None
    except ValueError as error:
        detail = str(error).removeprefix("value ")
        raise ToolInputError("value", f"{detail} ({type(value).__name__})") from None

    ureg = get_registry()
    source, source_compound = _parse_unit(ureg, "from_unit", payload["from_unit"])
    target, target_compound = _parse_unit(ureg, "to_unit", payload["to_unit"])
    if source.dimensionality != target.dimensionality:
        raise ToolInputError(
            "to_unit",
            f"cannot convert '{source}' {source.dimensionality} "
            f"to '{target}' {target.dimensionality}",
        )
    if _angle_power(ureg, source) != _angle_power(ureg, target):
        raise ToolInputError("to_unit", f"'{source}' and '{target}' have different angle powers")
    quantity = ureg.Quantity(value, source)
    # A compound such as (K/m)*m cancels to plain kelvin in Pint, but it is an
    # interval: it must never be read as an absolute temperature (au017).
    absolute_temperature = (
        source.dimensionality == {"[temperature]": 1}
        and not (source_compound or target_compound)
        and not any(
            name.startswith("delta_") for unit in (source, target) for name in unit._units
        )
    )
    multiplicative = quantity._is_multiplicative and ureg.Quantity(1.0, target)._is_multiplicative
    if not (multiplicative or absolute_temperature):
        raise ToolInputError(
            "from_unit",
            "offset or logarithmic units convert only as a plain temperature; "
            "use delta_degC or delta_degF for a difference",
        )
    if absolute_temperature and quantity.to("kelvin").magnitude < 0:
        raise ToolInputError("value", f"must be at or above absolute zero, got {value!r} {source}")
    result = float(quantity.to(target).magnitude)
    if not math.isfinite(result):
        raise ToolInputError("value", "gives a result outside the number range")

    units = (source, target)
    custom = _custom_units(units)
    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "package_version": _package_version(),
        "function": FUNCTION,
        "inputs": {
            "value": value,
            "from_unit": payload["from_unit"],
            "to_unit": payload["to_unit"],
        },
        "result": {
            "value": result,
            "from_unit": str(source),
            "to_unit": str(target),
        },
        "custom_units": [
            {
                "unit": name,
                "definition": CUSTOM_UNITS[name][0],
                "source": CUSTOM_UNITS[name][1],
            }
            for name in custom
        ],
        "notes": _notes(custom, units),
        "method": (
            "pint unit registry with the custom definitions listed; "
            "BTU is the International Table value, 1055.056 J"
        ),
        "source": {
            "address": FUNCTION_ADDRESS,
            "method_reference": (
                f"pint {pint.__version__} default registry; BTU and 42 gallon barrel "
                "checked against NIST SP 811, Appendix B.8"
            ),
            "data": "none bundled",
            "licence": "MIT (code); pint is BSD",
        },
    }
