"""Compatibility imports for digitalmodel.drilling_riser.integrity.

For annual_fatigue_damage, use positive infinity for N_f only when the
governing fatigue method permits zero damage for that range under the
actual loading spectrum. Under variable-amplitude loading, ranges below
the fatigue limit can still contribute damage.
"""

import warnings as _warnings

from ._moved import resolve as _resolve

_TARGET = "digitalmodel.drilling_riser.integrity"
__all__ = [
    "riser_effective_tension",
    "riser_collapse_pressure",
    "minimum_top_tension",
    "tensile_utilization",
    "bending_moment_from_offset",
    "combined_loading_utilization",
    "annual_fatigue_damage",
]

_warnings.warn(
    f"{__name__} moved to {_TARGET}",
    DeprecationWarning,
    stacklevel=2,
)


def __dir__():
    return sorted(set(globals()).union(__all__))


def __getattr__(name: str):
    if name in __all__:
        return _resolve(_TARGET, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
