# ABOUTME: Project-wide unit system enforcement policy.
# ABOUTME: Validates and optionally converts TrackedQuantity to a target unit system.

from __future__ import annotations

from loguru import logger

from assetutilities.units.input_parser import UNIT_SYSTEMS
from assetutilities.units.quantity import TrackedQuantity


class UnitSystemPolicy:
    """Enforces a consistent unit system across a project.

    Parameters
    ----------
    system:
        Unit system name — must be a key in UNIT_SYSTEMS (e.g. "SI", "inch",
        "metric_engineering").
    strict:
        If True, ``enforce()`` raises an error when a value uses the wrong
        unit instead of silently converting. Takes precedence over
        *auto_convert*.
    auto_convert:
        If True, ``enforce()`` converts values to the policy's expected unit.
        If False (and not *strict*), a mismatching value is returned unchanged
        and a warning is logged.
    """

    def __init__(
        self,
        system: str,
        strict: bool = False,
        auto_convert: bool = True,
    ) -> None:
        if system not in UNIT_SYSTEMS:
            raise ValueError(
                f"Unknown unit system '{system}'. "
                f"Available: {sorted(UNIT_SYSTEMS.keys())}"
            )
        self.system = system
        self.strict = strict
        self.auto_convert = auto_convert
        self._units = UNIT_SYSTEMS[system]

    def validate(
        self,
        tracked_quantity: TrackedQuantity,
        quantity_type: str,
    ) -> bool:
        """Check whether a TrackedQuantity uses the policy's expected unit.

        Returns True if the quantity's unit exactly matches the policy's unit
        for *quantity_type*, or if *quantity_type* is not defined in the policy.
        """
        expected = self._units.get(quantity_type)
        if expected is None:
            return True
        return str(tracked_quantity.units) == str(
            tracked_quantity._quantity.units.__class__(expected)
            if hasattr(tracked_quantity._quantity.units, "__class__")
            else expected
        )

    def enforce(
        self,
        tracked_quantity: TrackedQuantity,
        quantity_type: str,
    ) -> TrackedQuantity:
        """Enforce the policy on a TrackedQuantity.

        If the quantity type is unknown to the policy, returns unchanged.
        If strict mode is on and the unit doesn't match, raises ValueError,
        whatever *auto_convert* says.
        If auto_convert is on, converts to the expected unit; if it is off, logs
        a warning and returns the quantity unchanged.
        """
        expected = self._units.get(quantity_type)
        if expected is None:
            return tracked_quantity

        if self.validate(tracked_quantity, quantity_type):
            return tracked_quantity

        if self.strict:
            raise ValueError(
                f"Unit policy violation: expected '{expected}' for "
                f"'{quantity_type}', got '{tracked_quantity.units}'"
            )

        if not self.auto_convert:
            logger.warning(
                "Unit policy mismatch left unconverted: expected '{}' for '{}', got '{}'",
                expected,
                quantity_type,
                tracked_quantity.units,
            )
            return tracked_quantity

        return tracked_quantity.to(expected)
