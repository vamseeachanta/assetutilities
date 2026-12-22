"""Compatibility imports for digitalmodel.subsea.riser.dynamics.

The legacy crossflow_psd_amplitude entry point is retained for diagnostics
only. It raises NotImplementedError (#318). The old expression yielded m/s
and cannot supply a displacement in m.
"""

import warnings as _warnings

from ._moved import resolve as _resolve

_TARGET = "digitalmodel.subsea.riser.dynamics"
__all__ = [
    "tow_out_catenary_tension",
    "hydrodynamic_damping_ratio",
    "viv_fatigue_correction_factor",
    "norton_drag_coefficient",
    "vandiver_added_mass_coefficient",
    "smith_residual_collapse_factor",
    "crossflow_psd_amplitude",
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
