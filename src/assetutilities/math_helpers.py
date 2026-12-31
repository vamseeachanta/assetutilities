"""Shared math helpers — interpolation, numerical integration, and pipe geometry."""
import math
import sys
import warnings
from bisect import bisect_left
from typing import List, Union

from assetutilities.calculations import _checks


def _coordinate(name: str, value: float, *, positive: bool = False) -> Union[int, float]:
    """Accept finite real coordinates, strictly positive when requested."""
    if not isinstance(positive, bool):
        raise ValueError("positive must be a boolean")
    check = _checks.require_positive if positive else _checks.require_finite
    number = check(name, value)
    # Mixed subtraction rounds the integer operand even when the float is
    # an exact midpoint. Recover whole coordinates from the original scalar.
    if number.is_integer():
        whole = int(value)
        if whole == value:
            return whole
    return number


def _check_samples(xs: List[float], ys: List[float]) -> tuple:
    """Validate two sequences of finite reals and keep whole coordinates exact."""
    return (
        [_coordinate(f"xs[{i}]", value) for i, value in enumerate(xs)],
        [_checks.require_finite(f"ys[{i}]", value) for i, value in enumerate(ys)],
    )


def _check_interval(x: float, x0: float, x1: float, allow_extrapolation: bool = False) -> None:
    """Check validated coordinates against distinct bounds and a Python bool flag."""
    if not isinstance(allow_extrapolation, bool):
        raise ValueError("allow_extrapolation must be a boolean")
    if x0 == x1:
        raise ValueError("x0 and x1 must be distinct")
    lo, hi = min(x0, x1), max(x0, x1)
    if not lo <= x <= hi:
        message = f"x={x} is outside the interval [{lo}, {hi}]"
        if not allow_extrapolation:
            raise ValueError(message)
        warnings.warn(message + ", extrapolating", stacklevel=3)


def linear_interp(
    x: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    allow_extrapolation: bool = False,
) -> float:
    """Interpolate finite real values between distinct coordinates in either order.

    Outside the closed interval raise ValueError, or warn if the Python
    boolean allow_extrapolation is True.
    """
    x = _coordinate("x", x)
    x0 = _coordinate("x0", x0)
    x1 = _coordinate("x1", x1)
    y0 = _checks.require_finite("y0", y0)
    y1 = _checks.require_finite("y1", y1)
    _check_interval(x, x0, x1, allow_extrapolation)
    if x == x0:
        return y0
    if x == x1:
        return y1
    # Start from the nearer point to avoid cancelling the endpoint value.
    if abs(x - x1) < abs(x - x0):
        x0, y0, x1, y1 = x1, y1, x0, y0
    if abs(x1 - x0) > sys.float_info.max:
        # Comparing directly avoids converting an oversized integer span to float.
        x, x0, x1 = x / 2, x0 / 2, x1 / 2
    t = (x - x0) / (x1 - x0)
    if y0 < 0 < y1 or y1 < 0 < y0:
        return (1 - t) * y0 + t * y1
    return y0 + t * (y1 - y0)


def table_interp_1d(
    x: float, xs: List[float], ys: List[float]
) -> float:
    """Interpolate a finite real query within a strictly ascending grid.

    Both columns must contain the same number of finite reals, at least two.
    """
    xs, ys = _check_samples(xs, ys)
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have the same length")
    if len(xs) < 2:
        raise ValueError("Need at least two points")
    for i in range(len(xs) - 1):
        if xs[i + 1] <= xs[i]:
            raise ValueError("xs must be sorted in strictly ascending order")

    x = _coordinate("x", x)

    _check_interval(x, xs[0], xs[-1])
    i = bisect_left(xs, x)
    if xs[i] == x:
        return ys[i]
    return linear_interp(x, xs[i - 1], ys[i - 1], xs[i], ys[i])


def log_linear_interp(
    x: float, x0: float, y0: float, x1: float, y1: float
) -> float:
    """Interpolate positive finite reals in log space within distinct x bounds."""
    x = _coordinate("x", x, positive=True)
    x0 = _coordinate("x0", x0, positive=True)
    x1 = _coordinate("x1", x1, positive=True)
    y0 = _checks.require_positive("y0", y0)
    y1 = _checks.require_positive("y1", y1)
    # Compare in the original units. Adjacent floats can have equal logs.
    _check_interval(x, x0, x1)
    if x == x0:
        return y0
    if x == x1:
        return y1

    def log_ratio(a, b):
        if abs(a - b) < b / 2:
            return math.log1p((a - b) / b)
        return math.log(a) - math.log(b)

    t = log_ratio(x, x0) / log_ratio(x1, x0)
    y = math.exp(math.log(y0) + t * log_ratio(y1, y0))
    return max(min(y0, y1), min(y, max(y0, y1)))


def _check_integration_order(xs: List[float]) -> None:
    increasing = xs[0] < xs[-1]
    for left, right in zip(xs, xs[1:]):
        if left == right or (left < right) != increasing:
            raise ValueError("xs must be strictly increasing or strictly decreasing")


def trapezoidal(xs: List[float], ys: List[float]) -> float:
    """Integrate at least two finite real pairs on a strictly monotone grid.

    The signed trapezoidal integral has units of x times y.
    """
    xs, ys = _check_samples(xs, ys)
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have the same length")
    if len(xs) < 2:
        raise ValueError("Need at least two points")
    _check_integration_order(xs)
    total = 0.0
    for i in range(len(xs) - 1):
        dx = xs[i + 1] - xs[i]
        # Divide by an integer so even a span above float range can be halved.
        total += (dx / 2) * (ys[i] + ys[i + 1])
    return total


def simpsons(xs: List[float], ys: List[float]) -> float:
    """Integrate an odd count of at least three finite real pairs on a strictly monotone grid.

    Simpson's 1/3 rule requires equal widths within each pair of intervals
    (relative tolerance 1e-6). The signed result has units of x times y.
    """
    xs, ys = _check_samples(xs, ys)
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have the same length")
    n = len(xs)
    if n < 3 or n % 2 == 0:
        raise ValueError("Need an odd number of points (even number of intervals)")
    _check_integration_order(xs)
    total = 0.0
    for i in range(0, n - 2, 2):
        h = (xs[i + 2] - xs[i]) / 2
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


def _validate_pipe_dims(od_m: float, wt_m: float) -> tuple:
    """Validate outer diameter and wall thickness; return both as floats (#398)."""
    od_m = _checks.require_positive("od_m", od_m)
    wt_m = _checks.require_positive("wt_m", wt_m)
    if wt_m >= od_m / 2:
        raise ValueError(
            f"wt_m ({wt_m}) must be less than od_m/2 ({od_m / 2})"
        )
    return od_m, wt_m


def pipe_cross_section_area(od_m: float, wt_m: float) -> float:
    """Steel cross-section area of a pipe (m²).

    Args:
        od_m: Outer diameter in metres.
        wt_m: Wall thickness in metres.

    Returns:
        Cross-sectional area of the steel annulus in m².
    """
    od_m, wt_m = _validate_pipe_dims(od_m, wt_m)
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
    od_m, wt_m = _validate_pipe_dims(od_m, wt_m)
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
    od_m, wt_m = _validate_pipe_dims(od_m, wt_m)
    return pipe_moment_of_inertia(od_m, wt_m) / (od_m / 2.0)
