"""Tests for shared math helpers — interpolation and numerical integration."""
import pytest


class TestLinearInterpolation:
    def test_basic_interpolation(self):
        from assetutilities.math_helpers import linear_interp
        # y = 2x, interpolate at x=1.5
        result = linear_interp(x=1.5, x0=1.0, y0=2.0, x1=2.0, y1=4.0)
        assert abs(result - 3.0) < 1e-10

    def test_extrapolation_raises(self):
        from assetutilities.math_helpers import linear_interp
        with pytest.raises(ValueError, match="outside"):
            linear_interp(x=3.0, x0=1.0, y0=2.0, x1=2.0, y1=4.0)

    def test_extrapolation_requires_boolean(self):
        from assetutilities.math_helpers import linear_interp
        with pytest.raises(ValueError, match="allow_extrapolation"):
            linear_interp(12, 0, 100, 10, 50, allow_extrapolation="false")

    def test_extrapolation_allowed(self):
        from assetutilities.math_helpers import linear_interp
        with pytest.warns(UserWarning, match="outside"):
            result = linear_interp(x=3.0, x0=1.0, y0=2.0, x1=2.0, y1=4.0, allow_extrapolation=True)
        assert abs(result - 6.0) < 1e-10


class TestTableInterpolation:
    def test_1d_table_lookup(self):
        from assetutilities.math_helpers import table_interp_1d
        xs = [0.0, 1.0, 2.0, 3.0]
        ys = [0.0, 1.0, 4.0, 9.0]
        result = table_interp_1d(x=1.5, xs=xs, ys=ys)
        assert abs(result - 2.5) < 1e-10  # linear between (1,1) and (2,4)

    def test_at_exact_point(self):
        from assetutilities.math_helpers import table_interp_1d
        xs = [0.0, 1.0, 2.0]
        ys = [0.0, 10.0, 20.0]
        assert abs(table_interp_1d(x=1.0, xs=xs, ys=ys) - 10.0) < 1e-10

    def test_unsorted_raises(self):
        from assetutilities.math_helpers import table_interp_1d
        with pytest.raises(ValueError, match="sorted"):
            table_interp_1d(x=1.0, xs=[2.0, 1.0], ys=[1.0, 2.0])


class TestLogLinearInterpolation:
    def test_log_linear(self):
        from assetutilities.math_helpers import log_linear_interp
        # S-N curve: log10(N) = log10(a) - m*log10(S)
        # At S=100, N=1e6; at S=200, N=125000
        result = log_linear_interp(x=150.0, x0=100.0, y0=1e6, x1=200.0, y1=125000.0)
        assert result > 125000 and result < 1e6


class TestTrapezoidalIntegration:
    def test_constant_function(self):
        from assetutilities.math_helpers import trapezoidal
        xs = [0.0, 1.0, 2.0, 3.0]
        ys = [5.0, 5.0, 5.0, 5.0]
        assert abs(trapezoidal(xs, ys) - 15.0) < 1e-10

    def test_linear_function(self):
        from assetutilities.math_helpers import trapezoidal
        # integral of y=x from 0 to 2 = 2.0
        xs = [0.0, 0.5, 1.0, 1.5, 2.0]
        ys = [0.0, 0.5, 1.0, 1.5, 2.0]
        assert abs(trapezoidal(xs, ys) - 2.0) < 1e-10

    def test_mismatched_lengths_raises(self):
        from assetutilities.math_helpers import trapezoidal
        with pytest.raises(ValueError):
            trapezoidal([1.0, 2.0], [1.0])


class TestSimpsonsIntegration:
    def test_quadratic(self):
        from assetutilities.math_helpers import simpsons
        # integral of y=x^2 from 0 to 2 = 8/3 ≈ 2.6667
        xs = [0.0, 0.5, 1.0, 1.5, 2.0]
        ys = [x**2 for x in xs]
        result = simpsons(xs, ys)
        assert abs(result - 8.0/3.0) < 0.01

    def test_needs_odd_points(self):
        from assetutilities.math_helpers import simpsons
        # Simpson's needs odd number of points (even number of intervals)
        with pytest.raises(ValueError, match="odd"):
            simpsons([0, 1, 2, 3], [0, 1, 4, 9])


def test_simpsons_rejects_uneven_spacing():
    # The integral of x^2 over [0, 3] is 9; the 1/3 rule would give 6.5 here.
    import pytest

    from assetutilities.math_helpers import simpsons

    with pytest.raises(ValueError, match="evenly spaced"):
        simpsons([0, 1, 3], [0, 1, 9])
    # Pairs may differ from each other: x^2 over [0, 4] is 64/3.
    assert simpsons([0, 1, 2, 3, 4], [0, 1, 4, 9, 16]) == pytest.approx(64 / 3)
    assert simpsons([0, 0.5, 1, 2.5, 4], [0, 0.25, 1, 6.25, 16]) == pytest.approx(64 / 3)
    # Rounded steps, as numpy.linspace or repeated addition give them.
    xs = [0.1 * i for i in range(11)]
    assert simpsons(xs, [x**2 for x in xs]) == pytest.approx(1 / 3)


def test_table_interpolation_rejects_nan_query():
    import math

    from assetutilities.math_helpers import table_interp_1d

    with pytest.raises(ValueError, match="x.*finite"):
        table_interp_1d(math.nan, [0, 1, 2], [5, 6, 7])


@pytest.mark.parametrize("kind", ["linear", "log", "table"])
def test_strict_interpolation_bounds(kind):
    import math
    from assetutilities import math_helpers as mh

    # All three representations of y = 2x agree on the closed interval.
    def interpolate(x):
        if kind == "table":
            return mh.table_interp_1d(x, [1, 2, 3], [2, 4, 6])
        fn = mh.linear_interp if kind == "linear" else mh.log_linear_interp
        return fn(x, 3, 6, 1, 2)

    for outside in [math.nextafter(1, 0), math.nextafter(3, 4)]:
        with pytest.raises(ValueError, match="outside"):
            interpolate(outside)
    for x in [1, 1.000001, 1.999999, 2, 2.000001, 2.999999, 3]:
        assert interpolate(x) == pytest.approx(2*x, rel=1e-14)


def test_interpolation_matches_stored_points_exactly():
    from assetutilities import math_helpers as mh

    # Subtracting a large endpoint first can erase the small one.
    assert mh.linear_interp(2, 1, 1e20, 2, 1) == 1
    assert mh.table_interp_1d(2, [1, 2, 3], [1e20, 1, 2]) == 1


def test_log_endpoint_avoids_round_trip():
    from assetutilities.math_helpers import log_linear_interp

    assert log_linear_interp(2, 1, 2, 2, 7) == 7


@pytest.mark.parametrize("kind", ["linear", "log", "table"])
def test_interpolation_refuses_ambiguous_knots(kind):
    from assetutilities import math_helpers as mh

    with pytest.raises(ValueError, match="distinct|strictly"):
        if kind == "table":
            mh.table_interp_1d(2, [1, 2, 2, 3], [1, 2, 5, 6])
        else:
            fn = mh.linear_interp if kind == "linear" else mh.log_linear_interp
            fn(2, 2, 1, 2, 4)


@pytest.mark.parametrize("kind", ["trapezoidal", "simpsons"])
def test_integration_cannot_cancel_by_backtracking(kind):
    from assetutilities import math_helpers as mh

    integrate = getattr(mh, kind)
    # The signed integral of 1 over a span of 4 has magnitude 4.
    assert integrate([0, 1, 2, 3, 4], [1]*5) == pytest.approx(4)
    assert integrate([4, 3, 2, 1, 0], [1]*5) == pytest.approx(-4)
    for xs in ([0, 1, 2, 1, 0], [0, 1, 2, 2, 2]):
        with pytest.raises(ValueError, match="strictly"):
            integrate(xs, [1]*5)


def test_interpolation_across_large_signed_values():
    from assetutilities.math_helpers import linear_interp

    # The origin is the midpoint of both lines; a difference of 2e308 overflows.
    assert linear_interp(0, -1e308, -1, 1e308, 1) == 0
    assert linear_interp(0, -(10**308), -1, 10**308, 1) == 0
    assert linear_interp(0, -1, -1e308, 1, 1e308) == 0
