"""Shared magnitude checks for scalar and vector unit conversions."""

import cmath
from numbers import Complex, Number, Real


def _refused_type(value) -> bool:
    """A boolean, or a complex number that is not real (#369)."""
    return isinstance(value, bool) or (isinstance(value, Complex) and not isinstance(value, Real))


def check_magnitude(name, value, minimum=None):
    """Name the first invalid element, keeping the original type and shape.

    Booleans and complex numbers are refused (#369): a flag passed in place of
    a magnitude would otherwise convert as 1 or 0.
    """
    if isinstance(value, Number):
        if _refused_type(value):
            raise ValueError(f"{name} must be a real number, got {value!r}")
        if not cmath.isfinite(value):
            raise ValueError(f"{name} must be finite, got {value!r}")
        if minimum is not None and value < minimum:
            raise ValueError(f"{name} must be at least {minimum}, got {value!r}")
        return

    # Keep the scalar conversions usable without importing NumPy.
    import numpy as np

    values = np.asarray(value)
    if values.dtype.kind in "bc":
        if values.size == 0:
            raise ValueError(f"{name} must hold real numbers, got dtype {values.dtype}")
        index = np.unravel_index(0, values.shape)
        suffix = "".join(f"[{int(i)}]" for i in index)
        raise ValueError(f"{name}{suffix} must be a real number, got {values[index].item()!r}")
    invalid = ~np.isfinite(values)
    if minimum is not None:
        invalid |= values < minimum
    if np.any(invalid):
        index = np.unravel_index(invalid.argmax(), values.shape)
        suffix = "".join(f"[{int(i)}]" for i in index)
        check_magnitude(name + suffix, values[index].item(), minimum)
