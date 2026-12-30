"""Shared magnitude checks for scalar and vector unit conversions."""

import cmath
from numbers import Complex, Number, Real


def _refused_type(value) -> bool:
    """Reject flags, durations and non-real complex numbers."""
    # np.timedelta64 is also a NumPy integer. Keep plain scalars NumPy-free.
    if hasattr(value, "dtype"):
        import numpy as np

        if isinstance(value, np.timedelta64):
            return True
    return isinstance(value, bool) or (isinstance(value, Complex) and not isinstance(value, Real))


def check_magnitude(name, value, minimum=None):
    """Check finite real scalars and numeric arrays or sequences against an optional floor.

    Reject masked entries before NumPy exposes their underlying data.

    Booleans and complex numbers are refused (#369): a flag passed in place of
    a magnitude would otherwise convert as 1 or 0. Values that are not numbers
    (None, strings, dates, object arrays) raise ValueError naming the argument
    (#400), not the TypeError that ``np.isfinite`` would raise.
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

    # Converting to ndarray first would expose the masked backing values.
    if np.ma.is_masked(value):
        raise ValueError(f"{name} must not contain masked values")
    values = np.asarray(value)
    if isinstance(value, (list, tuple)) and values.dtype.kind in "iuf":
        # A mixed sequence such as [100, True] becomes [100, 1] in NumPy.
        for index, item in enumerate(value):
            check_magnitude(f"{name}[{index}]", item, minimum)
        return
    if values.dtype.kind not in "iufbc":
        # None, strings, bytes, dates and object arrays (#400): name the first
        # element that is not a real number, or the dtype when every element is.
        for index in np.ndindex(values.shape):
            item = values[index]
            if not isinstance(item, Number) or _refused_type(item):
                suffix = "".join(f"[{int(i)}]" for i in index)
                shown = item.item() if isinstance(item, np.generic) else item
                raise ValueError(f"{name}{suffix} must be a real number, got {shown!r}")
        raise ValueError(f"{name} must hold real numbers, got dtype {values.dtype}")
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
