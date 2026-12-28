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
    """Name the first invalid element, keeping the original type and shape.

    Accept finite real magnitudes at or above an optional inclusive minimum.
    Refuse flags, durations, complex numbers and masked entries before coercion.
    For None, strings, dates and object arrays, name the argument in a
    ValueError before calling ``np.isfinite`` (#400).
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

    # asarray discards a mask and exposes the underlying fill values.
    if np.ma.is_masked(value):
        index = np.unravel_index(value.mask.argmax(), value.shape)
        suffix = "".join(f"[{int(i)}]" for i in index)
        raise ValueError(f"{name}{suffix} must be a real number, got a masked entry")
    values = np.asarray(value)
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
