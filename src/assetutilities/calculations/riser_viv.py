"""Compatibility imports for digitalmodel.subsea.viv_analysis.riser."""

import warnings as _warnings

from ._moved import resolve as _resolve

_TARGET = "digitalmodel.subsea.viv_analysis.riser"
__all__ = [
    "drag_coefficient_smooth_cylinder",
    "drag_coefficient_bundle",
    "strouhal_frequency",
    "reduced_velocity",
    "viv_lock_in",
    "viv_amplitude_response",
    "sn_d_curve_cycles",
    "viv_fatigue_damage",
    "effective_tension",
    "riser_natural_frequency",
]

_warnings.warn(
    f"{__name__} moved to {_TARGET}",
    DeprecationWarning,
    stacklevel=2,
)


def __dir__():
    return sorted(set(globals()).union(__all__))


def __getattr__(name: str):
    if name in __all__ + ["_VR_LOCK_IN_LOW", "_VR_LOCK_IN_HIGH"]:
        return _resolve(_TARGET, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
