# ABOUTME: Casing and tubing pipe strength calculations per API 5C3 / ISO TR 10400.
# ABOUTME: Implements burst, collapse, tensile ratings for oil-country tubular goods (OCTG).

"""
Casing/Tubing Pipe Strength Calculations
=========================================
Standards covered:
  - API BULL 5C3: Formulas and Calculations for Casing, Tubing, Drill & Line Pipe
  - API TR 5C3 (2008): Technical Report on Equations and Calculations for Casing,
    Tubing, and Line Pipe Used as Casing or Tubing
  - ISO TR 10400, 1st Ed (2007): Equations and calculations for the properties of
    casing, tubing, drill pipe and line pipe used as casing or tubing

All pressures are in psi, forces in lbf, dimensions in inches unless noted.

Material strength is a caller input (issue #225): pass ``yield_strength_psi``
from your project's materials table. assetutilities ships no grade strengths;
the former ``PipeGrade`` enum is deprecated and will be removed in 0.3.0.
"""

import math
import numbers
from dataclasses import dataclass
from typing import Any, Optional

_YIELD_HINT = (
    "Pass yield_strength_psi=<SMYS in psi> from your project's materials table."
)


def _resolve_yield_strength_psi(
    grade: Any, yield_strength_psi: Optional[float], where: str, *, stacklevel: int
) -> float:
    """Return the yield strength [psi] from the explicit value or a grade object.

    An explicit ``yield_strength_psi`` always wins. Otherwise ``grade`` must
    expose ``yield_strength_psi`` (any caller-owned grade object will do); using
    the deprecated built-in ``PipeGrade`` emits a DeprecationWarning.
    """
    if yield_strength_psi is None:
        if grade is None:
            raise TypeError(f"{where} requires yield_strength_psi (psi). {_YIELD_HINT}")
        from assetutilities.constants import _legacy_steel_grades as legacy

        if isinstance(grade, legacy.PipeGrade):
            legacy.warn_deprecated(
                f"{where} with a built-in PipeGrade and no yield_strength_psi",
                _YIELD_HINT,
                stacklevel=stacklevel,
            )
        try:
            yield_strength_psi = grade.yield_strength_psi
        except AttributeError:
            raise TypeError(
                f"{where}: grade {grade!r} has no yield_strength_psi. {_YIELD_HINT}"
            ) from None
    # float() would accept True as 1 psi and a numeric string (#373).
    return _require_positive_in("yield_strength_psi", yield_strength_psi, where)


def _require_positive_in(name: str, value: Any, where: str) -> float:
    """Return ``value`` when it is a positive finite number, else raise naming it."""
    if (value is None or isinstance(value, bool) or not isinstance(value, numbers.Real)
            or not math.isfinite(value) or value <= 0.0):
        raise ValueError(f"{where}: {name} must be a positive finite number, got {value!r}")
    return float(value)


def _require_geometry(od_in: Any, wall_thickness_in: Any, where: str) -> tuple[float, float]:
    """Validate the bore and return Python floats to avoid fixed-width arithmetic."""
    od = _require_positive_in("od_in", od_in, where)
    wall = _require_positive_in("wall_thickness_in", wall_thickness_in, where)
    if not wall < od / 2.0:
        raise ValueError(
            f"{where}: wall_thickness_in must be less than od_in / 2 = {od / 2.0!r}, "
            f"got {wall_thickness_in!r} (the inside diameter would be zero or negative)"
        )
    return od, wall


# ---------------------------------------------------------------------------
# Pipe geometry dataclass
# ---------------------------------------------------------------------------

@dataclass
class CasingPipeProperties:
    """Geometric and material properties of a casing or tubing string.

    Supply ``yield_strength_psi`` from your own materials table. ``grade`` is
    an optional label; for back-compat, a grade object exposing
    ``yield_strength_psi`` is used when no explicit value is given (the
    deprecated built-in ``PipeGrade`` warns).

    Construction raises ValueError, naming the field, for an OD or wall that
    is missing, not positive or not finite, and for a wall of OD/2 or more
    (issue #330).
    """

    od_in: float
    """Nominal outside diameter, inches."""

    wall_thickness_in: float
    """Nominal wall thickness, inches."""

    grade: Optional[Any] = None
    """Optional grade label/object (deprecated as the source of yield strength)."""

    yield_strength_psi: Optional[float] = None
    """Specified minimum yield strength, psi (caller-supplied)."""

    def __post_init__(self) -> None:
        self.od_in, self.wall_thickness_in = _require_geometry(
            self.od_in, self.wall_thickness_in, "CasingPipeProperties"
        )
        self.yield_strength_psi = _resolve_yield_strength_psi(
            # warn -> resolve -> __post_init__ -> __init__ -> user code
            self.grade, self.yield_strength_psi, "CasingPipeProperties", stacklevel=5
        )

    @property
    def id_in(self) -> float:
        """Inside diameter, inches: ID = OD - 2*t."""
        od, wall = _require_geometry(self.od_in, self.wall_thickness_in, "id_in")
        return od - 2.0 * wall

    @property
    def cross_sectional_area_in2(self) -> float:
        """Steel cross-sectional area, in²: A = π/4 * (OD² - ID²)."""
        od, wall = _require_geometry(self.od_in, self.wall_thickness_in, "cross_sectional_area_in2")
        return math.pi / 4.0 * (od**2 - (od - 2.0 * wall)**2)

    @property
    def dt_ratio(self) -> float:
        """Diameter-to-thickness ratio: OD / t."""
        od, wall = _require_geometry(self.od_in, self.wall_thickness_in, "dt_ratio")
        return od / wall


# ---------------------------------------------------------------------------
# Ratings output dataclass
# ---------------------------------------------------------------------------

@dataclass
class CasingPipeRatings:
    """Consolidated strength ratings for a casing/tubing pipe."""

    burst_psi: float
    """Internal pressure at burst (Barlow formula), psi."""

    collapse_psi: float
    """External pressure at collapse (API 5C3 regime), psi."""

    tensile_yield_lbf: float
    """Axial tensile yield strength of pipe body, lbf."""

    temperature_f: float
    """Service temperature used for derating, °F."""

    derating_factor: float
    """Temperature derating factor applied to burst and tensile ratings."""


# ---------------------------------------------------------------------------
# Burst pressure rating (API 5C3 / ISO TR 10400)
# ---------------------------------------------------------------------------

def burst_pressure_rating(pipe: CasingPipeProperties) -> float:
    """
    API 5C3 / ISO TR 10400 burst pressure rating using the Barlow formula.

    P_burst = 0.875 * (2 * Yp * t) / OD

    The factor 0.875 accounts for the permissible wall-thickness under-tolerance
    (87.5 % of nominal wall per API Spec 5CT).

    Args:
        pipe: Casing/tubing geometric and material properties.

    Returns:
        Burst pressure rating in psi.
    """
    # The caller can edit the record after construction.
    od, t = _require_geometry(pipe.od_in, pipe.wall_thickness_in, "burst_pressure_rating")
    yp = _require_positive_in("yield_strength_psi", pipe.yield_strength_psi, "burst_pressure_rating")
    return 0.875 * (2.0 * yp * t) / od


# ---------------------------------------------------------------------------
# Collapse pressure rating (API 5C3 / ISO TR 10400)
# ---------------------------------------------------------------------------

# The collapse factors and regime boundaries are the empirical functions of the
# yield strength Yp [psi] given with the API Bull 5C3 / API TR 5C3 /
# ISO TR 10400 collapse equations. Evaluating them at Yp = 80,000 psi reproduces
# the tabulated N-80 values A = 3.071, B = 0.0667, C = 1955, F = 1.998,
# G = 0.0434 and the D/t boundaries 13.38, 22.47 and 31.02 (asserted in
# tests/modules/calculations/test_casing_pipe_collapse_regimes.py). The former
# nearest-grade lookup tables and the 0.45 plastic/transitional split are
# replaced by these functions (#284).

# API 5C3 elastic collapse equation constant [psi].
_ELASTIC_COLLAPSE_CONST = 46.95e6

# Verified range of the empirical fit in the catalogue comparisons (#276).
# Beyond this span the boundaries can cross and strength can reduce capacity.
MIN_YIELD_PSI = 40_000.0
MAX_YIELD_PSI = 125_000.0
MAX_TEMPERATURE_F = 400.0

COLLAPSE_REGIMES = ("yield", "plastic", "transitional", "elastic")


@dataclass(frozen=True)
class CollapseFactors:
    """API 5C3 collapse factors and D/t regime boundaries for one yield strength."""

    yield_strength_psi: float
    a: float
    b: float
    c_psi: float
    f: float
    g: float
    dt_yield_plastic: float
    dt_plastic_transitional: float
    dt_transitional_elastic: float


def collapse_factors(yield_strength_psi: float) -> CollapseFactors:
    """Return the API 5C3 collapse factors A, B, C, F, G and regime boundaries.

    Args:
        yield_strength_psi: Specified minimum yield strength, 40,000–125,000 psi.

    Returns:
        CollapseFactors; ``c_psi`` is in psi, the other factors are
        dimensionless, the boundaries are D/t ratios.
    """
    if (isinstance(yield_strength_psi, bool) or not isinstance(yield_strength_psi, numbers.Real)
            or not math.isfinite(yield_strength_psi) or yield_strength_psi <= 0.0):
        raise ValueError(
            f"yield_strength_psi must be a positive finite number, got {yield_strength_psi!r}"
        )
    yp = float(yield_strength_psi)
    if not MIN_YIELD_PSI <= yp <= MAX_YIELD_PSI:
        raise ValueError(
            f"yield_strength_psi outside the verified collapse range "
            f"[{MIN_YIELD_PSI}, {MAX_YIELD_PSI}], got {yp!r}"
        )
    a = 2.8762 + 0.10679e-5 * yp + 0.21301e-10 * yp**2 - 0.53132e-16 * yp**3
    b = 0.026233 + 0.50609e-6 * yp
    c = -465.93 + 0.030867 * yp - 0.10483e-7 * yp**2 + 0.36989e-13 * yp**3
    ba = b / a
    x = 3.0 * ba / (2.0 + ba)
    f = _ELASTIC_COLLAPSE_CONST * x**3 / (yp * (x - ba) * (1.0 - x) ** 2)
    g = f * ba
    dt_yp = (math.sqrt((a - 2.0) ** 2 + 8.0 * (b + c / yp)) + (a - 2.0)) / (
        2.0 * (b + c / yp)
    )
    dt_pt = yp * (a - f) / (c + yp * (b - g))
    dt_te = (2.0 + ba) / (3.0 * ba)
    return CollapseFactors(yp, a, b, c, f, g, dt_yp, dt_pt, dt_te)


def _yield_collapse_pressure(yp: float, dt_ratio: float) -> float:
    """API 5C3 yield-strength collapse: Pyc = 2*Yp*(D/t-1)/(D/t)²."""
    return 2.0 * yp * (dt_ratio - 1.0) / dt_ratio**2


def _elastic_collapse_pressure(dt_ratio: float) -> float:
    """API 5C3 elastic collapse: Pe = 46.95e6 / (D/t*(D/t-1)²)."""
    return _ELASTIC_COLLAPSE_CONST / (dt_ratio * (dt_ratio - 1.0) ** 2)


def _plastic_collapse_pressure(yp: float, dt_ratio: float) -> float:
    """API 5C3 plastic collapse: Pp = Yp*(A/(D/t) - B) - C."""
    k = collapse_factors(yp)
    return yp * (k.a / dt_ratio - k.b) - k.c_psi


def _transitional_collapse_pressure(yp: float, dt_ratio: float) -> float:
    """API 5C3 transitional collapse: Pt = Yp*(F/(D/t) - G)."""
    k = collapse_factors(yp)
    return yp * (k.f / dt_ratio - k.g)


def collapse_regime(pipe: CasingPipeProperties) -> str:
    """Return the API 5C3 collapse regime of the pipe: one of COLLAPSE_REGIMES.

    A D/t equal to a boundary takes the thicker-wall regime.
    """
    k = collapse_factors(pipe.yield_strength_psi)
    dt = pipe.dt_ratio
    if dt <= k.dt_yield_plastic:
        return "yield"
    if dt <= k.dt_plastic_transitional:
        return "plastic"
    if dt <= k.dt_transitional_elastic:
        return "transitional"
    return "elastic"


def collapse_pressure_rating(pipe: CasingPipeProperties) -> float:
    """
    API 5C3 / ISO TR 10400 collapse pressure rating.

    Selects the collapse regime (yield-strength, plastic, transitional,
    elastic) from the pipe D/t ratio and the regime boundaries of
    :func:`collapse_factors`, then applies that regime's equation.

    Args:
        pipe: Casing/tubing geometric and material properties.

    Returns:
        Collapse pressure rating in psi.
    """
    yp = _require_positive_in("yield_strength_psi", pipe.yield_strength_psi, "collapse_pressure_rating")
    dt = pipe.dt_ratio
    regime = collapse_regime(pipe)
    if regime == "yield":
        return _yield_collapse_pressure(yp, dt)
    if regime == "plastic":
        return _plastic_collapse_pressure(yp, dt)
    if regime == "transitional":
        return _transitional_collapse_pressure(yp, dt)
    return _elastic_collapse_pressure(dt)


# ---------------------------------------------------------------------------
# Axial tensile yield strength
# ---------------------------------------------------------------------------

def axial_tensile_yield_strength(pipe: CasingPipeProperties) -> float:
    """
    Axial tensile yield strength of the pipe body.

    F_yield = Yp * A_s

    where A_s is the steel cross-sectional area.

    Args:
        pipe: Casing/tubing geometric and material properties.

    Returns:
        Axial tensile yield force in lbf (psi * in² = lbf).

    Reference: derived here, pipe-body yield F = Yp * pi / 4 * (OD² - ID²),
    the same expression the ``casing_rating`` MCP tool states. The module
    header names API TR 5C3 (2008) and ISO TR 10400 (2007) for the casing
    ratings; the clause has not been checked.
    """
    yp = _require_positive_in("yield_strength_psi", pipe.yield_strength_psi, "axial_tensile_yield_strength")
    return yp * pipe.cross_sectional_area_in2


# ---------------------------------------------------------------------------
# Wall thickness for a given design pressure
# ---------------------------------------------------------------------------

def wall_thickness_for_design_pressure(
    od_in: float,
    design_pressure_psi: float,
    grade: Optional[Any] = None,
    *,
    yield_strength_psi: Optional[float] = None,
) -> float:
    """
    Required wall thickness to meet a burst design pressure.

    Rearranges the Barlow formula:
      t = P * OD / (0.875 * 2 * Yp)

    Args:
        od_in: Pipe outside diameter, inches.
        design_pressure_psi: Target burst design pressure, psi.
        grade: Deprecated source of yield strength (any object exposing
            ``yield_strength_psi``); ignored when ``yield_strength_psi`` is given.
        yield_strength_psi: Specified minimum yield strength Yp, psi, from the
            caller's materials table.

    Returns:
        Required wall thickness in inches (psi * in / psi).

    Raises:
        ValueError: If od_in or design_pressure_psi is not a positive finite
            number (issue #330), naming it, the yield strength is invalid, or
            the required wall is od_in / 2 or more, which happens at
            design_pressure_psi >= 0.875 * Yp (issue #374).

    Reference: derived here by solving the Barlow burst rating of
    :func:`burst_pressure_rating`, P = 0.875 * 2 * Yp * t / OD, for t.
    """
    od_in = _require_positive_in("od_in", od_in, "wall_thickness_for_design_pressure")
    design_pressure_psi = _require_positive_in(
        "design_pressure_psi", design_pressure_psi, "wall_thickness_for_design_pressure"
    )
    yp = _resolve_yield_strength_psi(
        grade, yield_strength_psi, "wall_thickness_for_design_pressure", stacklevel=4
    )
    wall = (design_pressure_psi * od_in) / (0.875 * 2.0 * yp)
    if not wall < od_in / 2.0:
        # t >= OD/2 leaves no bore; reached at P >= 0.875 * Yp (#374).
        raise ValueError(
            f"wall_thickness_for_design_pressure: design_pressure_psi {design_pressure_psi!r} "
            f"needs a wall of {wall!r} in, at least od_in / 2 = {od_in / 2.0!r}; "
            "no wall meets this pressure on the Barlow burst rating"
        )
    return wall


# ---------------------------------------------------------------------------
# Temperature derating factor
# ---------------------------------------------------------------------------

def temperature_derating_factor(temperature_f: float) -> float:
    """
    Yield strength derating factor as a function of temperature.

    Source
        This module uses an engineering assumption of 1.0 through 200 °F,
        then a decrease of 0.03 per 100 °F to 0.94 at 400 °F. Verify this
        curve against material-specific strength data at service temperature.

    Args:
        temperature_f: Service temperature in degrees Fahrenheit.

    Returns:
        Dimensionless derating factor in the range (0, 1].

    Raises:
        ValueError: If temperature_f is a bool, None, not a number, not
            finite, below absolute zero or above 400 °F (#373).
    """
    if (isinstance(temperature_f, bool) or not isinstance(temperature_f, numbers.Real)
            or not math.isfinite(temperature_f) or temperature_f < -459.67):
        raise ValueError(f"temperature_f must be finite and at least -459.67 °F, got {temperature_f!r}")
    if temperature_f > MAX_TEMPERATURE_F:
        raise ValueError(
            f"temperature_f outside derating range, maximum {MAX_TEMPERATURE_F} °F, "
            f"got {temperature_f!r}"
        )
    temperature_f = float(temperature_f)
    if temperature_f <= 200.0:
        return 1.0
    # Linear reduction: 1% per 33.3 °F above 200 °F (approximately)
    reduction_rate = 0.03 / 100.0  # 3 % per 100 °F
    excess = temperature_f - 200.0
    return 1.0 - reduction_rate * excess


# ---------------------------------------------------------------------------
# Convenience wrapper: rate_casing_pipe
# ---------------------------------------------------------------------------

def rate_casing_pipe(
    pipe: CasingPipeProperties,
    temperature_f: float = 70.0,
) -> CasingPipeRatings:
    """
    Compute casing ratings for yield strengths of 40,000–125,000 psi
    and temperatures from absolute zero through 400 °F.

    References
        Apply :func:`temperature_derating_factor` to :func:`burst_pressure_rating`
        and :func:`axial_tensile_yield_strength`. This correction is an engineering
        assumption. Verify it against material-specific strength data before use.
        :func:`collapse_pressure_rating` gives the ambient collapse pressure.

    Args:
        pipe: Casing/tubing geometric and material properties.
        temperature_f: Service temperature in degrees Fahrenheit (default 70 °F).

    Returns:
        CasingPipeRatings with burst, collapse, and tensile values.
    """
    derating = temperature_derating_factor(temperature_f)

    raw_burst = burst_pressure_rating(pipe)
    raw_tensile = axial_tensile_yield_strength(pipe)
    collapse = collapse_pressure_rating(pipe)

    return CasingPipeRatings(
        burst_psi=raw_burst * derating,
        collapse_psi=collapse,
        tensile_yield_lbf=raw_tensile * derating,
        temperature_f=float(temperature_f),
        derating_factor=derating,
    )


def __getattr__(name: str):
    if name == "PipeGrade":
        from assetutilities.constants import _legacy_steel_grades as legacy

        legacy.warn_deprecated("assetutilities.calculations.casing_pipe.PipeGrade", _YIELD_HINT)
        return legacy.PipeGrade
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
