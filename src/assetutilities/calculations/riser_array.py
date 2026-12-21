"""Compatibility imports for digitalmodel.subsea.riser.array."""

import warnings as _warnings

from ._moved import resolve as _resolve

_TARGET = "digitalmodel.subsea.riser.array"
__all__ = [
    "equivalent_diameter",
    "de_equivalencing_factor",
    "hydrodynamic_shadow_factor",
    "check_minimum_spacing",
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
