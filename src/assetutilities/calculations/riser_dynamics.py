"""Compatibility imports for digitalmodel.subsea.riser.dynamics.

The legacy crossflow_psd_amplitude entry point is retained for diagnostics
only. It raises NotImplementedError (#318). The old expression yielded m/s
and cannot supply a displacement in m.
"""

import warnings as _warnings
from typing import NoReturn as _NoReturn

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


def _withdrawn_crossflow(
    lift_coefficient: float,
    fluid_density: float,
    diameter: float,
    current_velocity: float,
    total_mass_per_unit_length: float,
    natural_frequency: float,
) -> _NoReturn:
    """Explain the withdrawn six-argument call without requiring digitalmodel.

    Args:
        lift_coefficient: Dimensionless lift coefficient.
        fluid_density: Fluid density [kg/m³].
        diameter: Outside diameter [m].
        current_velocity: Current speed [m/s].
        total_mass_per_unit_length: Total line mass [kg/m].
        natural_frequency: Natural frequency [Hz].

    Raises:
        NotImplementedError: Always.

    Reference: dimensional analysis in assetutilities #318. Dividing lift
    per length (N/m) by line mass (kg/m) and angular frequency (1/s)
    leaves a velocity (m/s).
    """
    raise NotImplementedError(
        "crossflow_psd_amplitude is withdrawn (#318). The former expression "
        "gave velocity in m/s. RMS displacement requires a response model, "
        "damping and a lift spectrum."
    )


def __getattr__(name: str):
    if name == "crossflow_psd_amplitude":
        # Keep the paired engine's diagnostic. Older engines may lack the
        # symbol or expose the former float-returning velocity calculation.
        try:
            diagnostic = _resolve(_TARGET, name)
        except (ImportError, AttributeError):
            return _withdrawn_crossflow
        if getattr(diagnostic, "__annotations__", {}).get("return") is _NoReturn:
            return diagnostic
        return _withdrawn_crossflow
    if name in __all__:
        return _resolve(_TARGET, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
