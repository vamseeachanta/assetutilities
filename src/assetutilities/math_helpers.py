"""Shared math helpers — interpolation, numerical integration, and pipe geometry."""
import math
from typing import List

from assetutilities.calculations import _checks


def _check_samples(xs: List[float], ys: List[float]) -> None:
    for name, values in (("xs", xs), ("ys", ys)):
        for i, value in enumerate(values):
            _checks.require_finite(f"{name}[{i}]", value)


def linear_interp(
    x: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    allow_extrapolation: bool = False,
) -> float:
    """Linear interpolation between two points."""
    for name, value in (("x", x), ("x0", x0), ("x1", x1), ("y0", y0), ("y1", y1)):
        _checks.require_finite(name, value)
    if not allow_extrapolation:
        lo, hi = min(x0, x1), max(x0, x1)
        if x < lo - 1e-12 or x > hi + 1e-12:
            raise ValueError(
                f"x={x} is outside the interval [{lo}, {hi}]"
            )
    t = (x - x0) / (x1 - x0)
    return y0 + t * (y1 - y0)


def table_interp_1d(
    x: float, xs: List[float], ys: List[float]
) -> float:
    """Piecewise-linear interpolation over a sorted table.

    Outside the table the first or last value is returned. NaN gives NaN.
    """
    _check_samples(xs, ys)
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have the same length")
    if len(xs) < 2:
        raise ValueError("Need at least two points")
    for i in range(len(xs) - 1):
        if xs[i + 1] < xs[i]:
            raise ValueError("xs must be sorted in ascending order")

    # NaN fails every comparison below and would come out as the last value.
    if math.isnan(x):
        return math.nan
    _checks.require_finite("x", x)

    # Clamp to table bounds
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]

    # Find bracketing interval
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            return linear_interp(x, xs[i], ys[i], xs[i + 1], ys[i + 1])

    return ys[-1]  # pragma: no cover


def log_linear_interp(
    x: float, x0: float, y0: float, x1: float, y1: float
) -> float:
    """Log-log interpolation (linear in log-log space)."""
    for name, value in (("x", x), ("x0", x0), ("x1", x1), ("y0", y0), ("y1", y1)):
        _checks.require_positive(name, value)
    log_x = math.log10(x)
    log_x0 = math.log10(x0)
    log_x1 = math.log10(x1)
    log_y0 = math.log10(y0)
    log_y1 = math.log10(y1)
    log_y = linear_interp(log_x, log_x0, log_y0, log_x1, log_y1, allow_extrapolation=True)
    return 10.0 ** log_y


def trapezoidal(xs: List[float], ys: List[float]) -> float:
    """Composite trapezoidal rule for numerical integration."""
    _check_samples(xs, ys)
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have the same length")
    if len(xs) < 2:
        raise ValueError("Need at least two points")
    total = 0.0
    for i in range(len(xs) - 1):
        dx = xs[i + 1] - xs[i]
        total += 0.5 * dx * (ys[i] + ys[i + 1])
    return total


def simpsons(xs: List[float], ys: List[float]) -> float:
    """Composite Simpson's 1/3 rule for numerical integration.

    The two intervals of each pair must have the same width; the rule is wrong
    otherwise, so uneven spacing raises ``ValueError``.
    """
    _check_samples(xs, ys)
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have the same length")
    n = len(xs)
    if n < 3 or n % 2 == 0:
        raise ValueError("Need an odd number of points (even number of intervals)")
    total = 0.0
    for i in range(0, n - 2, 2):
        h = (xs[i + 2] - xs[i]) / 2.0
        if not math.isclose(xs[i + 1] - xs[i], h, rel_tol=1e-6):
            raise ValueError(
                f"Simpson's rule needs evenly spaced points, got "
                f"{xs[i]}, {xs[i + 1]}, {xs[i + 2]}"
            )
        total += (h / 3.0) * (ys[i] + 4.0 * ys[i + 1] + ys[i + 2])
    return total


# ---------------------------------------------------------------------------
# Pipe cross-section geometry
# ---------------------------------------------------------------------------


def _validate_pipe_dims(od_m: float, wt_m: float) -> None:
    """Validate outer diameter and wall thickness for pipe geometry calculations."""
    _checks.require_positive("od_m", od_m)
    _checks.require_positive("wt_m", wt_m)
    if wt_m >= od_m / 2:
        raise ValueError(
            f"wt_m ({wt_m}) must be less than od_m/2 ({od_m / 2})"
        )


def pipe_cross_section_area(od_m: float, wt_m: float) -> float:
    """Steel cross-section area of a pipe (m²).

    Args:
        od_m: Outer diameter in metres.
        wt_m: Wall thickness in metres.

    Returns:
        Cross-sectional area of the steel annulus in m².
    """
    _validate_pipe_dims(od_m, wt_m)
    id_m = od_m - 2.0 * wt_m
    return math.pi / 4.0 * (od_m**2 - id_m**2)


def pipe_moment_of_inertia(od_m: float, wt_m: float) -> float:
    """Second moment of area of a pipe cross-section (m⁴).

    Args:
        od_m: Outer diameter in metres.
        wt_m: Wall thickness in metres.

    Returns:
        Second moment of area (I) in m⁴.
    """
    _validate_pipe_dims(od_m, wt_m)
    id_m = od_m - 2.0 * wt_m
    return math.pi / 64.0 * (od_m**4 - id_m**4)


def pipe_section_modulus(od_m: float, wt_m: float) -> float:
    """Elastic section modulus of a pipe (m³).

    Z = I / (OD / 2), where I is the second moment of area.

    Args:
        od_m: Outer diameter in metres.
        wt_m: Wall thickness in metres.

    Returns:
        Elastic section modulus (Z) in m³.
    """
    return pipe_moment_of_inertia(od_m, wt_m) / (od_m / 2.0)
