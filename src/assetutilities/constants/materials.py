# ABOUTME: Generic steel-grade record type and lookup over a caller-supplied grade table.
# ABOUTME: assetutilities ships no grade strengths (issue #225); STEEL_GRADES is deprecated.

from __future__ import annotations

import dataclasses
import math
from numbers import Real
from typing import Mapping, Optional

from ._numeric import _refused_type

_TABLE_HINT = (
    "Pass a table you own, e.g. get_steel_grade(name, table=my_grades), where "
    "my_grades maps grade names to SteelGrade records built from your project's "
    "materials table."
)


@dataclasses.dataclass(frozen=True)
class SteelGrade:
    """Immutable record of minimum specified mechanical properties for a steel grade.

    assetutilities does not populate any records; callers build them from their
    own materials table and pass that table to :func:`get_steel_grade`.

    Attributes:
        name:       Grade designation string.
        smys_pa:    Specified minimum yield strength in Pa.
        smus_pa:    Specified minimum ultimate strength in Pa (None if not published).
        reference:  Source standard or note.
    """

    name: str
    smys_pa: float
    smus_pa: Optional[float]
    reference: str

    def __post_init__(self) -> None:
        """Require finite positive real strengths in Pa, allowing an absent ultimate."""
        for field in ("smys_pa", "smus_pa"):
            value = getattr(self, field)
            if field == "smus_pa" and value is None:
                continue
            if (not isinstance(value, Real) or _refused_type(value)
                    or not math.isfinite(value) or value <= 0):
                raise ValueError(f"{field} must be a finite positive strength in Pa")


#: A caller-owned grade table: grade name -> SteelGrade.
SteelGradeTable = Mapping[str, SteelGrade]


def get_steel_grade(
    name: str,
    table: Optional[SteelGradeTable] = None,
) -> Optional[SteelGrade]:
    """Return the SteelGrade for ``name`` from the caller-supplied ``table``.

    Args:
        name: Grade designation string, as keyed in ``table``.
        table: Mapping of grade name to :class:`SteelGrade`, owned by the caller.
            Omitting it is deprecated: the call then falls back to the frozen
            pre-#225 snapshot and emits a DeprecationWarning. It will become a
            required argument in assetutilities 0.3.0.

    Returns:
        SteelGrade frozen dataclass, or None if ``name`` is not in the table.
        Its strengths are in Pa (``smys_pa``, ``smus_pa``).

    Reference: none of its own; the function only looks a record up. Each
    record's ``reference`` field names the source of its strengths, which the
    caller supplies with the table.
    """
    if table is None:
        from assetutilities.constants import _legacy_steel_grades as legacy

        legacy.warn_deprecated("get_steel_grade(name) without a table", _TABLE_HINT)
        table = legacy.LEGACY_STEEL_GRADES
    return table.get(name)


def __getattr__(name: str):
    if name == "STEEL_GRADES":
        from assetutilities.constants import _legacy_steel_grades as legacy

        legacy.warn_deprecated("assetutilities.constants.materials.STEEL_GRADES", _TABLE_HINT)
        return dict(legacy.LEGACY_STEEL_GRADES)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
