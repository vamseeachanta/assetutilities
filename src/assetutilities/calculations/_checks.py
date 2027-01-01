# ABOUTME: Shared input checks for the calculation functions: each raises ValueError naming the field.
# ABOUTME: Refuses missing, non-numeric, NaN and infinite values, and values outside a stated range.
"""Input checks shared by the calculation modules (#319 to #330).

Every check raises ``ValueError`` whose message starts with the argument
name, so a caller can tell which input was refused. ``None``, booleans,
strings, NumPy durations and dates, NaN and infinity are refused by every
check; a NaN would otherwise pass a comparison such as ``x <= 0`` and reach
a branch that returns an ordinary-looking number (#319).
"""
from __future__ import annotations

import math
import numbers


def _number(name: str, value: object) -> float:
    """Return ``value`` as a float, or raise when it is missing or not finite."""
    if value is None:
        raise ValueError(f"{name} is missing (got None)")
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a number, got {value!r}")
    # NumPy timedelta64 registers as numbers.Real, but float() drops its unit
    # (20 ns and 20000 ps both become plain numbers) or raises TypeError for
    # day units. Refuse NumPy durations and dates by dtype kind ("m", "M").
    if getattr(getattr(value, "dtype", None), "kind", None) in ("m", "M"):
        raise ValueError(f"{name} must be a number, not a duration or date, got {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return number


def require_finite(name: str, value: object) -> float:
    """Any finite number."""
    return _number(name, value)


def require_positive(name: str, value: object) -> float:
    """A finite number above zero."""
    number = _number(name, value)
    if not number > 0.0:
        raise ValueError(f"{name} must be positive, got {value!r}")
    return number


def require_non_negative(name: str, value: object) -> float:
    """A finite number of zero or more."""
    number = _number(name, value)
    if not number >= 0.0:
        raise ValueError(f"{name} must be non-negative, got {value!r}")
    return number


def require_in_range(
    name: str,
    value: object,
    low: float,
    high: float,
    *,
    high_inclusive: bool = True,
) -> float:
    """A finite number in [low, high], or [low, high) when ``high_inclusive`` is False."""
    number = _number(name, value)
    low = _number(f"{name} low", low)
    high = _number(f"{name} high", high)
    above_high = number > high if high_inclusive else number >= high
    if number < low or above_high:
        bracket = "]" if high_inclusive else ")"
        raise ValueError(f"{name} must be in [{low:g}, {high:g}{bracket}, got {value!r}")
    return number
