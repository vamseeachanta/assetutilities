# ABOUTME: Domain package for industry-specific unit mappings and converters.
# ABOUTME: Exports energy, metocean, and offshore domain modules.

"""Domain-specific unit adapters for energy, metocean, and offshore engineering."""

import numpy as np

from assetutilities.constants._numeric import check_magnitude

__all__ = ["energy", "metocean", "offshore"]


def _scalar_magnitude(value, minimum=None) -> float:
    """Keep missing observations and fixed-width arithmetic out of Pint."""
    if not np.isscalar(value) or np.ma.is_masked(value):
        raise ValueError("value must be a real number (unmasked scalar)")
    check_magnitude("value", value)
    result = float(value)
    if minimum is not None:
        check_magnitude("value", result, minimum)
    return result
