# ABOUTME: TrackedQuantity wraps pint.Quantity with provenance tracking.
# ABOUTME: Records creation, conversion, and arithmetic history for audit trails.

from __future__ import annotations

import operator
from dataclasses import dataclass
from datetime import datetime, timezone
from numbers import Number
from typing import Any, Optional

import numpy as np

import pint

from assetutilities.constants._numeric import check_magnitude
from assetutilities.units.registry import get_registry


def _reject_booleans(name: str, value: Any) -> None:
    """Check before Pint can promote a mixed sequence to a numeric array."""
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{name} must be a real number, got {value!r}")
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _reject_booleans(f"{name}[{index}]", item)


def _check_quantity(name: str, quantity: pint.Quantity) -> None:
    """Validate in the supplied unit so errors identify the actual input."""
    minimum = None
    if quantity.dimensionality == {"[temperature]": 1} and not any(
        unit.startswith("delta_") for unit in quantity.units._units
    ):
        zero = quantity._REGISTRY.Quantity(0, "kelvin")
        minimum = zero.to(quantity.units).magnitude
    check_magnitude(name, quantity.magnitude, minimum)


@dataclass
class ProvenanceEntry:
    """A single provenance record for a tracked quantity."""

    timestamp: datetime
    operation: str
    source: str
    from_unit: Optional[str] = None
    to_unit: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "operation": self.operation,
            "source": self.source,
            "from_unit": self.from_unit,
            "to_unit": self.to_unit,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProvenanceEntry:
        return cls(
            timestamp=datetime.fromisoformat(data["timestamp"]),
            operation=data["operation"],
            source=data["source"],
            from_unit=data.get("from_unit"),
            to_unit=data.get("to_unit"),
        )


class TrackedQuantity:
    """A pint.Quantity wrapper that records provenance for every operation.

    Arithmetic returns a new quantity with one more step in its history.
    Comparisons convert units and leave the history out, so 1 m equals 100 cm.
    Array quantities compare element by element, as NumPy arrays do.
    """

    # A NumPy array on the left of an operator hands over to this class, instead
    # of calling it for each element.
    __array_priority__ = 1000

    def __init__(
        self,
        value: Any,
        unit: str,
        source: str = "",
        registry: Any = None,
    ) -> None:
        ureg = registry or get_registry()
        _reject_booleans("value", value)
        self._quantity = ureg.Quantity(value, unit)
        _check_quantity("value", self._quantity)
        self._provenance: list[ProvenanceEntry] = [
            ProvenanceEntry(
                timestamp=datetime.now(timezone.utc),
                operation="created",
                source=source,
                from_unit=None,
                to_unit=str(self._quantity.units),
            )
        ]

    @property
    def magnitude(self) -> Any:
        """Raw numeric value (float or ndarray)."""
        return self._quantity.magnitude

    @property
    def units(self) -> Any:
        """Pint unit object."""
        return self._quantity.units

    @property
    def provenance(self) -> list[ProvenanceEntry]:
        """Full provenance history."""
        return list(self._provenance)

    @property
    def dimensions(self) -> str:
        """Human-readable dimensionality string (e.g. '[length]', '[mass] / [time] ** 2')."""
        return str(self._quantity.dimensionality)

    def _unit_quantity(self, unit: str) -> Any:
        """One *unit*, from the registry this quantity was created with."""
        return self._quantity._REGISTRY.Quantity(1, unit)

    def is_compatible(self, other: Any) -> bool:
        """Check if this quantity is dimensionally compatible with *other*.

        *other* can be a TrackedQuantity or a unit string (e.g. ``"ft"``).
        """
        if isinstance(other, str):
            other_qty = self._unit_quantity(other)
        elif isinstance(other, TrackedQuantity):
            other_qty = other._quantity
        else:
            other_qty = other
        return self._quantity.is_compatible_with(other_qty)

    def check_dimensions(self, expected: str) -> None:
        """Assert dimensional compatibility; raise ``ValueError`` on mismatch.

        *expected* can be a dimensionality string (e.g. ``"[length]"``) or a
        unit string (e.g. ``"ft"``).
        """
        # Try as a dimensionality string first (contains '[')
        if "[" in expected:
            actual = str(self._quantity.dimensionality)
            if actual != expected:
                raise ValueError(
                    f"Dimension mismatch: quantity has {actual}, "
                    f"expected {expected}"
                )
        else:
            # Treat as a unit string
            ref_qty = self._unit_quantity(expected)
            if not self._quantity.is_compatible_with(ref_qty):
                actual = str(self._quantity.dimensionality)
                expected_dim = str(ref_qty.dimensionality)
                raise ValueError(
                    f"Dimension mismatch: quantity has {actual}, "
                    f"expected {expected_dim} (unit '{expected}')"
                )

    def to(self, unit: str) -> TrackedQuantity:
        """Convert to a different unit and record the conversion."""
        _check_quantity("value", self._quantity)
        from_unit = str(self._quantity.units)
        converted = self._quantity.to(unit)

        result = TrackedQuantity.__new__(TrackedQuantity)
        result._quantity = converted
        result._provenance = list(self._provenance)
        result._provenance.append(
            ProvenanceEntry(
                timestamp=datetime.now(timezone.utc),
                operation="converted",
                source="",
                from_unit=from_unit,
                to_unit=str(converted.units),
            )
        )
        return result

    def __float__(self) -> float:
        return float(self._quantity.magnitude)

    def __repr__(self) -> str:
        return (
            f"TrackedQuantity({self._quantity.magnitude}, "
            f"'{self._quantity.units}', "
            f"provenance={len(self._provenance)})"
        )

    # --- Arithmetic ---

    @staticmethod
    def _from_pint(
        quantity: Any,
        operation: str,
        left_prov: list[ProvenanceEntry],
        right_prov: list[ProvenanceEntry],
    ) -> TrackedQuantity:
        """Build a TrackedQuantity from a raw pint Quantity after arithmetic."""
        result = TrackedQuantity.__new__(TrackedQuantity)
        result._quantity = quantity
        result._provenance = list(left_prov) + list(right_prov)
        result._provenance.append(
            ProvenanceEntry(
                timestamp=datetime.now(timezone.utc),
                operation=operation,
                source="",
                from_unit=None,
                to_unit=str(quantity.units),
            )
        )
        return result

    def _other_prov(self, other: Any) -> list[ProvenanceEntry]:
        if isinstance(other, TrackedQuantity):
            return list(other._provenance)
        return []

    def _other_qty(self, other: Any, name: str = "other") -> Any:
        # The exposed array can be edited after construction.
        _check_quantity("value", self._quantity)
        if isinstance(other, TrackedQuantity):
            other = other._quantity
        if isinstance(other, pint.Quantity):
            _check_quantity(name, other)
        elif self._is_operand(other):
            check_magnitude(name, other)
        return other

    @staticmethod
    def _is_operand(other: Any) -> bool:
        """Tell whether *other* is a number, an array or a quantity."""
        return isinstance(
            other, (TrackedQuantity, pint.Quantity, Number, np.ndarray, list, tuple)
        )

    def _mismatch(
        self, other: Any, operation: str, error: Exception, reflected: bool = False
    ) -> Exception:
        """Build the error for operands whose dimensions do not fit together."""
        from assetutilities.units.exceptions import UnitMismatchError

        is_quantity = isinstance(other, (TrackedQuantity, pint.Quantity))
        left, right = self.units, other.units if is_quantity else other
        if reflected:
            left, right = right, left
        return UnitMismatchError.from_dimensions(
            operation=operation,
            left_unit=left,
            right_unit=right,
            original_error=error,
        )

    def _arithmetic_op(
        self, other: Any, operation: str, op_func: Any
    ) -> TrackedQuantity:
        """Execute an arithmetic operation with engineering-friendly error handling."""
        try:
            name = "exponent" if operation == "power" else "other"
            result_qty = op_func(self._quantity, self._other_qty(other, name))
        except pint.errors.DimensionalityError as e:
            raise self._mismatch(other, operation, e) from e
        return self._from_pint(
            result_qty, operation, self._provenance, self._other_prov(other)
        )

    def _reflected_op(self, other: Any, operation: str, op_func: Any) -> Any:
        """Execute ``other <op> self`` for a number, array or pint quantity."""
        if not self._is_operand(other):
            return NotImplemented
        try:
            result_qty = op_func(self._other_qty(other), self._quantity)
        except pint.errors.DimensionalityError as e:
            raise self._mismatch(other, operation, e, reflected=True) from e
        return self._from_pint(result_qty, operation, self._provenance, [])

    def __add__(self, other: Any) -> TrackedQuantity:
        return self._arithmetic_op(
            other, "add", lambda a, b: a + b
        )

    def __sub__(self, other: Any) -> TrackedQuantity:
        return self._arithmetic_op(
            other, "subtract", lambda a, b: a - b
        )

    def __mul__(self, other: Any) -> TrackedQuantity:
        return self._from_pint(
            self._quantity * self._other_qty(other),
            "multiply",
            self._provenance,
            self._other_prov(other),
        )

    def __truediv__(self, other: Any) -> TrackedQuantity:
        return self._from_pint(
            self._quantity / self._other_qty(other),
            "divide",
            self._provenance,
            self._other_prov(other),
        )

    def __radd__(self, other: Any) -> TrackedQuantity:
        return self._reflected_op(other, "add", operator.add)

    def __rsub__(self, other: Any) -> TrackedQuantity:
        return self._reflected_op(other, "subtract", operator.sub)

    def __rmul__(self, other: Any) -> TrackedQuantity:
        return self._reflected_op(other, "multiply", operator.mul)

    def __rtruediv__(self, other: Any) -> TrackedQuantity:
        return self._reflected_op(other, "divide", operator.truediv)

    def __pow__(self, exponent: Any) -> TrackedQuantity:
        return self._arithmetic_op(exponent, "power", operator.pow)

    def __neg__(self) -> TrackedQuantity:
        _check_quantity("value", self._quantity)
        return self._from_pint(-self._quantity, "negate", self._provenance, [])

    def __abs__(self) -> TrackedQuantity:
        _check_quantity("value", self._quantity)
        return self._from_pint(abs(self._quantity), "absolute", self._provenance, [])

    # --- Comparison ---

    def __eq__(self, other: Any) -> Any:
        """Compare the value with its unit. Different dimensions are not equal."""
        if not self._is_operand(other):
            return NotImplemented
        return self._quantity == self._other_qty(other)

    def __ne__(self, other: Any) -> Any:
        if not self._is_operand(other):
            return NotImplemented
        return self._quantity != self._other_qty(other)

    # Unit conversion rounds, so equal values in different units cannot promise
    # equal hashes. ``hash()`` raises TypeError instead.
    __hash__ = None  # type: ignore[assignment]

    def _order_op(self, other: Any, op_func: Any) -> Any:
        if not self._is_operand(other):
            return NotImplemented
        operand = self._other_qty(other)
        try:
            return op_func(self._quantity, operand)
        except pint.errors.DimensionalityError as e:
            raise self._mismatch(other, "compare", e) from e
        except ValueError as e:
            # pint refuses a plain number next to a value with a unit.
            if isinstance(other, Number):
                raise self._mismatch(other, "compare", e) from e
            raise

    def __lt__(self, other: Any) -> Any:
        return self._order_op(other, operator.lt)

    def __le__(self, other: Any) -> Any:
        return self._order_op(other, operator.le)

    def __gt__(self, other: Any) -> Any:
        return self._order_op(other, operator.gt)

    def __ge__(self, other: Any) -> Any:
        return self._order_op(other, operator.ge)

    # --- Serialization ---

    def to_dict(self) -> dict[str, Any]:
        mag = self._quantity.magnitude
        if isinstance(mag, np.ndarray):
            mag_serialized = mag.tolist()
        else:
            mag_serialized = mag
        return {
            "magnitude": mag_serialized,
            "unit": str(self._quantity.units),
            "provenance": [p.to_dict() for p in self._provenance],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrackedQuantity:
        tq = cls(data["magnitude"], data["unit"])
        tq._provenance = [
            ProvenanceEntry.from_dict(p) for p in data.get("provenance", [])
        ]
        return tq


# A pint quantity on the left of an operator hands over to TrackedQuantity.
# Otherwise pint takes the tracked quantity for a plain number and loses its unit.
pint.compat.upcast_type_map[
    f"{TrackedQuantity.__module__}.{TrackedQuantity.__qualname__}"
] = TrackedQuantity
