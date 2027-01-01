# ABOUTME: Parses YAML/JSON config values into TrackedQuantity instances.
# ABOUTME: Infers units from field names and unit system conventions.

from __future__ import annotations

from numbers import Real
from typing import Any, Optional

from assetutilities.constants._numeric import check_magnitude
from assetutilities.units.quantity import TrackedQuantity

UNIT_SYSTEMS: dict[str, dict[str, str]] = {
    "inch": {
        "length": "inch",
        "stress": "psi",
        "pressure": "psi",
        "force": "lbf",
        "moment": "lbf * inch",
        "temperature": "degF",
        "mass": "lb",
    },
    "SI": {
        "length": "m",
        "stress": "Pa",
        "pressure": "Pa",
        "force": "N",
        "moment": "N * m",
        "temperature": "degC",
        "mass": "kg",
    },
    "metric_engineering": {
        "length": "mm",
        "stress": "MPa",
        "pressure": "MPa",
        "force": "kN",
        "moment": "kN * m",
        "temperature": "degC",
        "mass": "kg",
    },
}

FIELD_QUANTITY_MAP: dict[str, str] = {
    "thickness": "length",
    "breadth": "length",
    "width": "length",
    "height": "length",
    "depth": "length",
    "diameter": "length",
    "radius": "length",
    "length": "length",
    "youngs_modulus": "stress",
    "yield_strength": "stress",
    "ultimate_strength": "stress",
    "stress": "stress",
    "pressure": "pressure",
    "wave_height": "length",
    "water_depth": "length",
    "force": "force",
    "moment": "moment",
    "weight": "force",
    "temperature": "temperature",
    "temp": "temperature",
    "mass": "mass",
}


def parse_config_value(
    value: Any,
    field_name: str,
    unit_system: str = "SI",
    explicit_unit: Optional[str] = None,
    source: str = "config",
) -> Any:
    """Parse a single config value into a TrackedQuantity when possible.

    If *explicit_unit* is provided it is used directly.  Otherwise the unit is
    inferred from *field_name* via ``FIELD_QUANTITY_MAP`` and the chosen
    *unit_system*.  If the field name is not recognised and no explicit unit is
    given, the raw *value* is returned unchanged.

    Parameters
    ----------
    value:
        The numeric (or non-numeric) value from a config dict.
    field_name:
        The key name in the config, used to infer the physical quantity.
    unit_system:
        One of the keys in ``UNIT_SYSTEMS`` (default ``"SI"``).
    explicit_unit:
        Overrides the inferred unit and must match a known field's dimension.
    source:
        Provenance label recorded in the TrackedQuantity.

    Returns
    -------
    TrackedQuantity or the raw value if no unit can be determined.
    """
    # bool is an int subclass, but a flag is never a physical magnitude.
    if isinstance(value, bool) or not isinstance(value, Real):
        return value

    quantity_type = FIELD_QUANTITY_MAP.get(field_name)
    if quantity_type is None and explicit_unit is None:
        return value

    # Engineering dimensions and strengths are magnitudes. Stresses and
    # gauge pressures can be signed.
    if quantity_type in ("length", "mass") or field_name in (
        "youngs_modulus", "yield_strength", "ultimate_strength",
    ):
        check_magnitude(field_name, value, minimum=0)
    if explicit_unit is not None:
        if not explicit_unit.strip():
            raise ValueError(f"{field_name}: explicit_unit must be nonblank")
        unit = explicit_unit
    else:
        system = UNIT_SYSTEMS.get(unit_system)
        if system is None:
            raise ValueError(
                f"Unknown unit system '{unit_system}'. "
                f"Available systems: {list(UNIT_SYSTEMS.keys())}"
            )

        unit = system.get(quantity_type)
        if unit is None:
            return value

    try:
        quantity = TrackedQuantity(value, unit, source=source)
        if explicit_unit is not None and quantity_type is not None:
            quantity.check_dimensions(UNIT_SYSTEMS["SI"][quantity_type])
        return quantity
    except ValueError as exc:
        raise ValueError(f"{field_name}: {exc}") from exc


def parse_config_section(
    config_dict: dict[str, Any],
    unit_system: str = "SI",
    source: str = "config",
) -> dict[str, Any]:
    """Parse all numeric values in a config dict into TrackedQuantity where possible.

    Non-numeric values pass through unchanged.  Each key is checked against
    ``FIELD_QUANTITY_MAP`` to determine whether a unit can be inferred.

    Parameters
    ----------
    config_dict:
        A flat dictionary of configuration key-value pairs.
    unit_system:
        One of the keys in ``UNIT_SYSTEMS`` (default ``"SI"``).
    source:
        Provenance label recorded in each TrackedQuantity.

    Returns
    -------
    A new dictionary with the same keys.  Numeric values whose field name is
    recognised are wrapped in TrackedQuantity; everything else is unchanged.
    """
    result: dict[str, Any] = {}
    for key, value in config_dict.items():
        result[key] = parse_config_value(
            value, key, unit_system=unit_system, source=source
        )
    return result
