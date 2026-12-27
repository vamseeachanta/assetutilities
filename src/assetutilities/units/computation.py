# ABOUTME: Provides the @unit_checked decorator for unit-safe computations.
# ABOUTME: Validates, converts, and tracks units across function boundaries.

from __future__ import annotations

import functools
import inspect
from numbers import Number
from typing import Any, Callable

import numpy as np

from assetutilities.units.quantity import (
    ProvenanceEntry,
    TrackedQuantity,
    _check_quantity,
    _reject_booleans,
)
from assetutilities.units.registry import get_registry


def unit_checked(**unit_specs: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator factory that validates and converts units on function arguments.

    Keyword arguments map parameter names to expected pint unit strings.  The
    special key ``_return`` specifies the unit to attach to the return value.

    When a parameter is a ``TrackedQuantity`` it is converted to the expected
    unit (recording provenance), and its magnitude is extracted before the
    function body runs.  Raw magnitudes with declared units must be finite
    and absolute temperatures must be at least 0 K. Raw and tracked inputs
    may be mixed. Raw values pass through unchanged. Dimensional tracked
    inputs require declared units. Undeclared dimensionless inputs are
    converted to plain ratios.

    The return value is wrapped in a ``TrackedQuantity`` if ``_return`` is
    specified **and** at least one input was a ``TrackedQuantity``.

    Example
    -------
    >>> @unit_checked(length="m", force="N", area="m**2", _return="Pa")
    ... def simple_stress(length, force, area):
    ...     return force / area
    """
    return_unit: str | None = unit_specs.pop("_return", None)

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()

            had_tracked = False
            provenance_entries: list[ProvenanceEntry] = []

            for name, value in list(bound.arguments.items()):
                expected_unit = unit_specs.get(name)

                if isinstance(value, TrackedQuantity):
                    had_tracked = True
                    if expected_unit is None:
                        if value._quantity.dimensionality:
                            raise ValueError(f"{name} requires a declared unit")
                        expected_unit = "dimensionless"
                    converted = value.to(expected_unit)
                    provenance_entries.extend(converted.provenance)
                    bound.arguments[name] = converted.magnitude
                elif expected_unit is not None:
                    _reject_booleans(name, value)
                    if isinstance(value, (Number, list, tuple, np.ndarray)):
                        _check_quantity(name, get_registry().Quantity(value, expected_unit))

            # bound.args/kwargs keep *args, **kwargs and positional-only
            # parameters in place, which fn(**arguments) does not.
            result = fn(*bound.args, **bound.kwargs)

            if return_unit is not None and had_tracked:
                source = f"{fn.__module__}.{fn.__qualname__}"
                tq = TrackedQuantity(result, return_unit, source=source)
                # Prepend the input provenance so the full history is retained
                tq._provenance = provenance_entries + tq._provenance
                return tq

            return result

        return wrapper

    return decorator
