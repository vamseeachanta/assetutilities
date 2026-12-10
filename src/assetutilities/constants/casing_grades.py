# ABOUTME: Generic API 5CT-style casing/tubing grade record type (caller supplies the values).
# ABOUTME: assetutilities ships no grade strengths (issue #225); CASING_GRADES is deprecated.
from dataclasses import dataclass


@dataclass(frozen=True)
class CasingGrade:
    """Immutable record of minimum specified mechanical properties for a casing grade.

    assetutilities does not populate any records; callers build them from their
    own materials table.

    Attributes:
        name:        Grade designation string.
        smys_mpa:    Specified Minimum Yield Strength in MPa.
        suts_mpa:    Specified Minimum Ultimate Tensile Strength in MPa.
        grade_group: API 5CT group ("1" through "4").
    """

    name: str
    smys_mpa: float
    suts_mpa: float
    grade_group: str


def __getattr__(name: str):
    if name == "CASING_GRADES":
        from assetutilities.constants import _legacy_steel_grades as legacy

        legacy.warn_deprecated(
            "assetutilities.constants.casing_grades.CASING_GRADES",
            "Build CasingGrade records from your project's materials table.",
        )
        return dict(legacy.LEGACY_CASING_GRADES)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
