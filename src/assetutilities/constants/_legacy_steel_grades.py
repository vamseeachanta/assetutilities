# ABOUTME: DEPRECATED quarantine of the steel-grade strength snapshots assetutilities used to ship.
# ABOUTME: Read only by the deprecation shims; scheduled for deletion in assetutilities 0.3.0 (issue #225).
"""Frozen snapshots of the deprecated steel-grade tables (do not use).

assetutilities is generic and no longer owns steel-grade strength data
(issue #225). Callers pass SMYS/SMTS values in themselves, or pass a grade
table they own, for example digitalmodel's canonical materials table.

The deprecated names retain their original strengths except for a correction
to C110 minimum tensile strength (828 to 793 MPa). C110 and P110 also have
corrected groups (2 and 3). See Nippon Steel catalog P003en, p. 7.
The line pipe records cite the source snapshot for their exact values.

==============================================  =====================================
Deprecated public name                          Snapshot here
==============================================  =====================================
``assetutilities.constants.FY_*``               :data:`LEGACY_FY_PA`
``assetutilities.constants.materials.STEEL_GRADES``
  and ``get_steel_grade(name)`` without table   :data:`LEGACY_STEEL_GRADES`
``assetutilities.constants.casing_grades.CASING_GRADES``
                                                :data:`LEGACY_CASING_GRADES`
``assetutilities.calculations.pipeline_dnv.MATERIAL_GRADES``
                                                :data:`LEGACY_DNV_MATERIAL_GRADES`
``assetutilities.calculations.casing_pipe.PipeGrade``
                                                :class:`PipeGrade`
==============================================  =====================================

The snapshots are intentionally **not reconciled**. They disagree with each
other (X65 SMYS 448 vs 450 MPa, X70 482 vs 483 MPa, X65 SMTS 530 vs 535 MPa),
and silently changing a deprecated value would be worse than removing it.
Reconciled values live with the caller-side canonical table.

``tests/unit/test_no_steel_grade_literals.py`` exempts exactly this file
and fails if any module other than the four shims imports it.
"""
from __future__ import annotations

import warnings
from enum import Enum
from types import MappingProxyType

from assetutilities.constants.casing_grades import CasingGrade
from assetutilities.constants.materials import SteelGrade

REMOVAL_VERSION = "0.3.0"


def warn_deprecated(old: str, replacement: str, *, stacklevel: int = 3) -> None:
    """Emit the issue #225 DeprecationWarning for a steel-grade name or call.

    ``stacklevel=3`` points at the caller of the shim (module ``__getattr__``
    or shimmed function) rather than at the shim itself.
    """
    warnings.warn(
        f"{old} is deprecated and will be removed in assetutilities "
        f"{REMOVAL_VERSION}: assetutilities no longer ships steel-grade "
        f"strengths (issue #225). {replacement}",
        DeprecationWarning,
        stacklevel=stacklevel,
    )

# Formerly ``assetutilities.constants.FY_*`` (Pa).
LEGACY_FY_PA = MappingProxyType({
    "FY_A36": 250e6,
    "FY_A572_GR50": 345e6,
    "FY_X42": 290e6,
    "FY_X52": 358e6,
    "FY_X60": 413e6,
    "FY_X65": 448e6,
    "FY_X70": 483e6,
    "FY_X80": 552e6,
})

_API5L_REF = "assetutilities src/assetutilities/constants/materials.py at ebde0e83c6e8 (legacy snapshot)"

# Formerly ``assetutilities.constants.materials.STEEL_GRADES`` (Pa).
LEGACY_STEEL_GRADES = MappingProxyType({
    g.name: g
    for g in (
        SteelGrade("API 5L X42", smys_pa=290e6, smus_pa=414e6, reference=_API5L_REF),
        SteelGrade("API 5L X52", smys_pa=358e6, smus_pa=455e6, reference=_API5L_REF),
        SteelGrade("API 5L X60", smys_pa=413e6, smus_pa=517e6, reference=_API5L_REF),
        SteelGrade("API 5L X65", smys_pa=448e6, smus_pa=530e6, reference=_API5L_REF),
        SteelGrade("API 5L X70", smys_pa=482e6, smus_pa=565e6, reference=_API5L_REF),
        SteelGrade("API 5L X80", smys_pa=552e6, smus_pa=621e6, reference=_API5L_REF),
        SteelGrade("ASTM A36", smys_pa=250e6, smus_pa=400e6, reference="ASTM A36/A36M-19"),
        SteelGrade("ASTM A572 Grade 42", smys_pa=290e6, smus_pa=414e6, reference="ASTM A572/A572M-21"),
        SteelGrade("ASTM A572 Grade 50", smys_pa=345e6, smus_pa=448e6, reference="ASTM A572/A572M-21"),
        SteelGrade("ASTM A572 Grade 60", smys_pa=415e6, smus_pa=517e6, reference="ASTM A572/A572M-21"),
        SteelGrade("ASTM A572 Grade 65", smys_pa=450e6, smus_pa=550e6, reference="ASTM A572/A572M-21"),
    )
})

# Formerly ``assetutilities.constants.casing_grades.CASING_GRADES`` (MPa).
LEGACY_CASING_GRADES = MappingProxyType({
    "H40": CasingGrade("H40", smys_mpa=276, suts_mpa=414, grade_group="1"),
    "J55": CasingGrade("J55", smys_mpa=379, suts_mpa=517, grade_group="1"),
    "K55": CasingGrade("K55", smys_mpa=379, suts_mpa=655, grade_group="1"),
    "N80": CasingGrade("N80", smys_mpa=552, suts_mpa=689, grade_group="1"),
    "L80": CasingGrade("L80", smys_mpa=552, suts_mpa=655, grade_group="2"),
    "C90": CasingGrade("C90", smys_mpa=621, suts_mpa=689, grade_group="2"),
    "T95": CasingGrade("T95", smys_mpa=655, suts_mpa=724, grade_group="2"),
    "C110": CasingGrade("C110", smys_mpa=758, suts_mpa=793, grade_group="2"),
    "P110": CasingGrade("P110", smys_mpa=758, suts_mpa=862, grade_group="3"),
    "Q125": CasingGrade("Q125", smys_mpa=862, suts_mpa=931, grade_group="4"),
})

# Formerly ``assetutilities.calculations.pipeline_dnv.MATERIAL_GRADES`` (Pa).
LEGACY_DNV_MATERIAL_GRADES = MappingProxyType({
    "X52": MappingProxyType({"f_y": 358e6, "f_u": 455e6}),
    "X60": MappingProxyType({"f_y": 413e6, "f_u": 517e6}),
    "X65": MappingProxyType({"f_y": 450e6, "f_u": 535e6}),
    "X70": MappingProxyType({"f_y": 482e6, "f_u": 565e6}),
})


class PipeGrade(Enum):
    """DEPRECATED: API/ISO casing grades with minimum yield strength in psi.

    Formerly ``assetutilities.calculations.casing_pipe.PipeGrade``; kept
    byte-for-byte (including the value aliases K55->J55, L80->N80, T95->C95).
    Pass ``yield_strength_psi`` to the casing_pipe functions instead.
    """

    J55 = 55_000
    K55 = 55_000
    N80 = 80_000
    L80 = 80_000
    C90 = 90_000
    C95 = 95_000
    T95 = 95_000
    P110 = 110_000
    Q125 = 125_000

    @property
    def yield_strength_psi(self) -> float:
        """Minimum yield strength in psi (deprecated snapshot)."""
        return float(self.value)
