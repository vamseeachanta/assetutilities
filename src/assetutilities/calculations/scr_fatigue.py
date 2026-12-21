"""Compatibility imports for digitalmodel.subsea.catenary_riser.scr_fatigue."""

import warnings as _warnings

from ._moved import resolve as _resolve

_TARGET = "digitalmodel.subsea.catenary_riser.scr_fatigue"
__all__ = [
    "keulegan_carpenter_number",
    "soil_interaction_fatigue_factor",
    "fatigue_damage_tdz",
    "scr_sn_fatigue_life",
    "allen_viv_amplitude_ratio",
    "brooks_viv_screening",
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
