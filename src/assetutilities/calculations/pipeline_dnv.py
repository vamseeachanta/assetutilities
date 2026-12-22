"""Compatibility imports for digitalmodel.subsea.pipeline.simplified_checks.

Burst, containment and combined loading are simplified screens. Engineering
acceptance under DNV-OS-F101 (October 2013) remains unevaluated (#192).
Compare Section 5 D201 (containment), D202 (burst resistance) and D605
(load-controlled combined loading under internal overpressure). The legacy
module's D300 and D500 pointers concern other checks. See the pipeline
qualification limits in docs/api/gallery-guide.md before using these results.
"""

import warnings as _warnings

from ._moved import resolve as _resolve

_TARGET = "digitalmodel.subsea.pipeline.simplified_checks"
__all__ = [
    "burst_pressure_capacity",
    "pressure_containment_check",
    "local_buckling_combined_loading",
    "von_mises_equivalent_stress",
    "buckle_arrest_capacity",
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
    if name == "MATERIAL_GRADES":
        from assetutilities.constants import _legacy_steel_grades as legacy

        legacy.warn_deprecated(
            "assetutilities.calculations.pipeline_dnv.MATERIAL_GRADES",
            "Pass f_y / f_u [Pa] from your project's materials table.",
        )
        return {k: dict(v) for k, v in legacy.LEGACY_DNV_MATERIAL_GRADES.items()}
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
