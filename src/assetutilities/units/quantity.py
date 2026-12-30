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


def _is_delta(quantity: pint.Quantity) -> bool:
    return any(unit.startswith("delta_") for unit in quantity.units._units)


def _is_temperature(quantity: Any) -> bool:
    return isinstance(quantity, pint.Quantity) and quantity.dimensionality == {"[temperature]": 1}


def _absolute_temperature(quantity: Any) -> bool:
    return _is_temperature(quantity) and not _is_delta(quantity)


def _check_quantity(name: str, quantity: pint.Quantity) -> None:
    """Validate in the supplied unit so errors identify the actual input."""
    minimum = None
    if _absolute_temperature(quantity):
        zero = quantity._REGISTRY.Quantity(0, "kelvin")
        minimum = zero.to(quantity.units).magnitude
    check_magnitude(name, quantity.magnitude, minimum)


def _prepare_magnitude(value: Any, name: str = "value") -> Any:
    """Validate finite, unmasked real scalars, sequences or arrays before scaling."""
    check_magnitude(name, value)
    if isinstance(value, (list, tuple)):
        value = np.asarray(value)
    if isinstance(value, (np.float16, np.float32)):
        return float(value)
    if isinstance(value, np.ndarray) and value.dtype.kind == "f" and value.itemsize < 8:
        return value.astype(float)
    return value


def _arithmetic_operand(value: Any) -> Any:
    """Widen fixed-width integers for calculations, keeping original audit data."""
    if isinstance(value, pint.Quantity):
        magnitude = _arithmetic_operand(value.magnitude)
        if magnitude is not value.magnitude:
            return value._REGISTRY.Quantity(magnitude, value.units)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.ndarray) and value.dtype.kind in "iu":
        return value.astype(float)
    return value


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

    Magnitudes and numeric operands must be finite, unmasked real scalars,
    sequences or arrays. Absolute temperatures start at zero kelvin.
    Temperature differences are signed.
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
        self._quantity = ureg.Quantity(_prepare_magnitude(value), unit)
        self.validate()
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
                    f"Dimension mismatch: quantity has {actual}, expected {expected}"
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

    def validate(self) -> None:
        """Recheck the current magnitude, including edits to exposed arrays."""
        _check_quantity("value", self._quantity)

    def _target_unit(self, unit: str) -> str:
        """Resolve a Pint unit name, using its interval scale for differences."""
        if _is_temperature(self._quantity) and _is_delta(self._quantity):
            registry = self._quantity._REGISTRY
            target = str(registry.Unit(unit))
            if target == "kelvin" and "delta_kelvin" not in registry:
                return "delta_degC"
            if "delta_" + target in registry:
                return "delta_" + target
        return unit

    def to(self, unit: str) -> TrackedQuantity:
        """Convert to a different unit and record the conversion."""
        self.validate()
        from_unit = str(self._quantity.units)
        converted = self._quantity.to(self._target_unit(unit))
        _check_quantity("value", converted)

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
        # Reduce scaled ratios (m/cm), but keep degrees and percent as given.
        if self._quantity.dimensionless and len(self.units._units) > 1:
            return float(self._quantity)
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
        _check_quantity("result", quantity)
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
        """Accept finite, unmasked real operands, bare or in tracked or Pint units.

        Absolute temperatures must be at least zero kelvin. Intervals are signed.
        """
        self.validate()
        if isinstance(other, TrackedQuantity):
            other = other._quantity
        elif isinstance(other, pint.Quantity):
            # Widen before both the absolute-zero check and any offset conversion.
            magnitude = _prepare_magnitude(other.magnitude, name)
            if magnitude is not other.magnitude:
                other = other._REGISTRY.Quantity(magnitude, other.units)
        elif self._is_operand(other):
            return _prepare_magnitude(other, name)
        else:
            raise TypeError(f"Unsupported {name} operand: {type(other).__name__}")
        _check_quantity(name, other)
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
        self, other: Any, operation: str, op_func: Any, reflected: bool = False
    ) -> TrackedQuantity:
        """Apply a supported operator to finite, unmasked real scalars or arrays.

        Either operand may carry Pint units. Rectangular sequences and arrays
        must broadcast. Multipliers and divisors can include scaled ratios.
        Absolute temperatures must stay at or above zero kelvin, while
        temperature intervals may be signed.
        """
        try:
            name = "exponent" if operation == "power" else "other"
            left = _arithmetic_operand(self._quantity)
            right = _arithmetic_operand(self._other_qty(other, name))
            if reflected:
                left, right = right, left
            # Array division by zero produces inf or nan. Validate every result
            # below, independently of the caller's NumPy warning settings.
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                if (
                    operation in ("multiply", "divide")
                    and isinstance(left, pint.Quantity)
                    and isinstance(right, pint.Quantity)
                ):
                    # Let Pint reduce delta_K/K (also inside heat) before
                    # its K can cancel a reading. For (K / delta_mK) * delta_K,
                    # cancel the two intervals together below instead.
                    left, right = (
                        q.to_reduced_units()
                        if _is_delta(q)
                        and "[temperature]" not in q.dimensionality
                        and "[temperature]" in partner.dimensionality
                        and (operation == "divide" or not _is_delta(partner))
                        else q
                        for q, partner in ((left, right), (right, left))
                    )
                result_qty = op_func(left, right)
                if operation in ("multiply", "divide"):
                    # In K * delta_K / delta_mK the interval powers sum to
                    # zero. Let Pint apply their scale and keep the absolute
                    # unit for validation, regardless of operation order.
                    units = result_qty.units._units
                    intervals = {
                        unit: power
                        for unit, power in units.items()
                        if unit.startswith("delta_")
                    }
                    if intervals and sum(intervals.values()) == 0:
                        result_qty = result_qty.to(units.remove(intervals))
            if (
                operation == "subtract"
                and _absolute_temperature(left)
                and _absolute_temperature(right)
                and not _is_delta(result_qty)
            ):
                registry = result_qty._REGISTRY
                result_qty = result_qty.to(
                    "delta_kelvin" if "delta_kelvin" in registry else "delta_degC"
                )
        except pint.errors.DimensionalityError as e:
            raise self._mismatch(other, operation, e, reflected) from e
        return self._from_pint(
            result_qty, operation, self._provenance, self._other_prov(other)
        )

    def _reflected_op(self, other: Any, operation: str, op_func: Any) -> Any:
        """Execute ``other <op> self`` for a number, array or pint quantity."""
        if not self._is_operand(other):
            return NotImplemented
        return self._arithmetic_op(other, operation, op_func, reflected=True)

    def __add__(self, other: Any) -> TrackedQuantity:
        return self._arithmetic_op(other, "add", operator.add)

    def __sub__(self, other: Any) -> TrackedQuantity:
        return self._arithmetic_op(other, "subtract", operator.sub)

    def __mul__(self, other: Any) -> TrackedQuantity:
        return self._arithmetic_op(other, "multiply", operator.mul)

    def __truediv__(self, other: Any) -> TrackedQuantity:
        return self._arithmetic_op(other, "divide", operator.truediv)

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
        self.validate()
        return self._from_pint(
            -_arithmetic_operand(self._quantity), "negate", self._provenance, []
        )

    def __abs__(self) -> TrackedQuantity:
        self.validate()
        return self._from_pint(
            abs(_arithmetic_operand(self._quantity)), "absolute", self._provenance, []
        )

    # --- Comparison ---

    def __eq__(self, other: Any) -> Any:
        """Compare quantities or finite real operands with broadcastable shapes."""
        temperature = _is_temperature(self._quantity)
        if not temperature and not self._is_operand(other):
            return NotImplemented
        operand = self._other_qty(other)
        if temperature and _is_temperature(operand):
            if _is_delta(self._quantity) != _is_delta(operand):
                shape = np.broadcast_shapes(
                    np.shape(self.magnitude), np.shape(operand.magnitude)
                )
                return np.zeros(shape, dtype=bool) if shape else False
            # Offset conversions can differ by a few floating-point steps at freezing.
            equal = np.isclose(
                self._quantity.to("K").magnitude,
                operand.to("K").magnitude,
                rtol=0,
                atol=1e-12,
            )
            return bool(equal) if np.ndim(equal) == 0 else equal
        return self._quantity == operand

    def __ne__(self, other: Any) -> Any:
        equal = self.__eq__(other)
        if equal is NotImplemented:
            return NotImplemented
        return ~equal if isinstance(equal, np.ndarray) else not equal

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
        self.validate()
        mag = self._quantity.magnitude
        if isinstance(mag, np.ndarray):
            mag_serialized = mag.tolist()
        elif isinstance(mag, np.generic):
            mag_serialized = mag.item()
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
