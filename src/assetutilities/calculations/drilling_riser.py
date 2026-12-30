"""Compatibility imports for digitalmodel.drilling_riser.screening.

The legacy pressure adjustment uses total weight in lbf divided by pi².
Length is checked but does not enter the ratio. The attribution to Kim
(1975) remains unverified. See docs/audits/riser-pipeline-347.md (#325).
"""

import warnings as _warnings
from inspect import signature as _signature

from ._moved import resolve as _resolve
from ._precision import guard_pressure_boundary as _guard_pressure_boundary

_TARGET = "digitalmodel.drilling_riser.screening"
__all__ = [
    "gardner_bottom_tension",
    "gardner_top_tension",
    "kim_natural_frequency_with_pressure",
    "grant_faired_drag_coefficient",
    "jacobsen_suppression_damage_ratio",
    "dsouza_flex_riser_effective_weight",
    "vandiver_lock_in_velocity",
    "miller_mud_column_pressure",
    "imas_scr_response_amplification",
    "berner_riser_effective_tension",
]

_warnings.warn(
    f"{__name__} moved to {_TARGET}",
    DeprecationWarning,
    stacklevel=2,
)


def __dir__():
    return sorted(set(globals()).union(__all__))


def __getattr__(name: str):
    if name == "kim_natural_frequency_with_pressure":
        screen = _resolve(_TARGET, name)
        # digitalmodel #5901 added mode_number and replaced W/pi² with
        # taut-string tension. That engine owns its cancellation check.
        if "mode_number" in _signature(screen).parameters:
            return screen
        return _guard_pressure_boundary(screen, __name__)
    if name in __all__:
        return _resolve(_TARGET, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
