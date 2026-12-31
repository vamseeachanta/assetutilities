"""NumPy fixed-width integer inputs give the same answers as Python floats (#398).

Each expected value is the closed-form result. Before #398 the arithmetic ran in
the caller's NumPy integer type, so ``int8``, ``uint16`` and ``int32`` inputs
wrapped around with only a ``RuntimeWarning``.
"""

import math
import warnings

import numpy as np
import pytest

from assetutilities import math_helpers as mh

INT_TYPES = (np.int8, np.uint16, np.int32)


@pytest.fixture(autouse=True)
def _overflow_is_an_error():
    # A wrapped integer only warns; make that a failure.
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        with np.errstate(over="raise"):
            yield


# The six cases of #398, from benchmarks/engineering_utilities/cases.yaml.
def test_linear_interp_int8_grid():
    assert mh.linear_interp(np.int8(0), np.int8(-100), 0.0, np.int8(100), 2.0) == pytest.approx(1.0)


def test_linear_interp_uint16_falling_values():
    assert mh.linear_interp(0.5, 0.0, np.uint16(500), 1.0, np.uint16(100)) == pytest.approx(300.0)


def test_table_interp_uint16_values():
    ys = np.array([900, 500, 100], dtype=np.uint16)
    assert mh.table_interp_1d(1.5, [0, 1, 2], ys) == pytest.approx(300.0)


def test_trapezoidal_uint16_decreasing_grid():
    xs = np.array([300, 200, 100], dtype=np.uint16)
    assert mh.trapezoidal(xs, [1, 1, 1]) == pytest.approx(-200.0)


def test_simpsons_int8_grid():
    xs = np.array([-100, 0, 100], dtype=np.int8)
    assert mh.simpsons(xs, [1, 1, 1]) == pytest.approx(200.0)


def test_pipe_inertia_int32_millimetres():
    # pi/64 * (273**4 - 247**4) mm4
    expected = math.pi / 64.0 * (273.0**4 - 247.0**4)
    assert mh.pipe_moment_of_inertia(np.int32(273), np.int32(13)) == pytest.approx(expected, rel=1e-12)
    assert expected == pytest.approx(8.99513e7, rel=1e-5)


# Every function, every fixed-width type: same answer as plain floats.
@pytest.mark.parametrize("dtype", INT_TYPES)
def test_every_function_matches_float_inputs(dtype):
    def as_type(values):
        return np.array(values, dtype=dtype)

    xs, ys = [0, 50, 100], [100, 60, 0]
    cases = [
        (mh.linear_interp, (dtype(25), dtype(0), dtype(100), dtype(50), dtype(60)), (25.0, 0.0, 100.0, 50.0, 60.0)),
        (mh.table_interp_1d, (dtype(75), as_type(xs), as_type(ys)), (75.0, [float(v) for v in xs], [float(v) for v in ys])),
        (mh.log_linear_interp, (dtype(20), dtype(10), dtype(100), dtype(40), dtype(1)), (20.0, 10.0, 100.0, 40.0, 1.0)),
        (mh.trapezoidal, (as_type(xs[::-1]), as_type(ys)), ([float(v) for v in xs[::-1]], [float(v) for v in ys])),
        (mh.simpsons, (as_type(xs[::-1]), as_type(ys)), ([float(v) for v in xs[::-1]], [float(v) for v in ys])),
        (mh.pipe_cross_section_area, (dtype(120), dtype(10)), (120.0, 10.0)),
        (mh.pipe_moment_of_inertia, (dtype(120), dtype(10)), (120.0, 10.0)),
        (mh.pipe_section_modulus, (dtype(120), dtype(10)), (120.0, 10.0)),
    ]
    for fn, int_args, float_args in cases:
        got = fn(*int_args)
        assert isinstance(got, float), fn.__name__
        assert got == pytest.approx(fn(*float_args), rel=1e-12), fn.__name__


@pytest.mark.parametrize("dtype", INT_TYPES)
def test_endpoint_returns_a_float(dtype):
    assert type(mh.linear_interp(dtype(0), dtype(0), dtype(7), dtype(1), dtype(9))) is float
    assert type(mh.table_interp_1d(1, [0, 1, 2], np.array([5, 7, 9], dtype=dtype))) is float
    assert type(mh.log_linear_interp(dtype(10), dtype(10), dtype(3), dtype(20), dtype(5))) is float


@pytest.fixture(params=[int, np.int64])
def epoch_ns(request):
    # https://numpy.org/doc/stable/reference/arrays.datetime.html
    return request.param(np.datetime64("2024-01-01", "ns").astype(np.int64))


def test_nanosecond_interpolation(epoch_ns):
    t = epoch_ns
    assert mh.linear_interp(t + 5000, t, 0, t + 10000, 100) == 50.0
    assert mh.table_interp_1d(t + 5000, [t, t + 10000], [0, 100]) == 50.0
    # At this epoch the log-coordinate fraction differs from 1/2 by < 1e-14.
    assert mh.log_linear_interp(t + 5000, t, 1, t + 10000, 4) == pytest.approx(2.0)


@pytest.mark.parametrize("fn", [mh.linear_interp, mh.table_interp_1d, mh.log_linear_interp])
def test_float_midpoint_between_integer_nanoseconds(epoch_ns, fn):
    a, b = epoch_ns - 5000, epoch_ns + 5000
    x = (a + b) / 2
    # The midpoint is representable. Rounding either endpoint first costs 120 ns.
    assert int(x) == int(epoch_ns)
    if fn is mh.table_interp_1d:
        assert fn(x, [a, b], [0, 100]) == 50.0
    elif fn is mh.log_linear_interp:
        # 4 ** (log(x/a) / log(b/a)), evaluated with 65 decimal digits.
        assert fn(x, a, 1, b, 4) == pytest.approx(2.000000000000002, rel=1e-15)
    else:
        assert fn(x, a, 0, b, 100) == 50.0


@pytest.mark.parametrize("integrate", [mh.trapezoidal, mh.simpsons])
@pytest.mark.parametrize("step", [100, -100])
def test_float_midpoint_on_integer_grid(epoch_ns, integrate, step):
    a, b = epoch_ns - step, epoch_ns + step
    # NIST DLMF §3.5(i)–(ii). Integrating one gives the signed span.
    assert integrate([a, (a + b) / 2, b], [1, 1, 1]) == 2 * step


def test_integer_query_between_float_nanoseconds(epoch_ns):
    # Each float endpoint is exact, but the query is only one ns from the left.
    a, b = float(epoch_ns), float(epoch_ns + 256)
    assert mh.linear_interp(epoch_ns + 1, a, 0, b, 256) == 1.0


@pytest.mark.parametrize("integrate", [mh.trapezoidal, mh.simpsons])
def test_integrate_across_large_signed_integers(integrate):
    # Half the span is representable even though the full span exceeds float range.
    bound = 10**308
    xs = [-bound, bound] if integrate is mh.trapezoidal else [-bound, 0, bound]
    assert integrate(xs, [0.5] * len(xs)) == pytest.approx(1e308)


@pytest.mark.parametrize("fn", [mh.linear_interp, mh.log_linear_interp, mh.table_interp_1d])
def test_query_before_first_nanosecond_rejected(epoch_ns, fn):
    t = epoch_ns
    with pytest.raises(ValueError, match="outside"):
        if fn is mh.table_interp_1d:
            fn(t - 100, [t, t + 10000], [1, 2])
        else:
            fn(t - 100, t, 1, t + 10000, 2)


# NIST DLMF §3.5(i): triangle area = base / 2, unit integral = grid span.
def test_nanosecond_trapezoid(epoch_ns):
    t = epoch_ns
    assert mh.trapezoidal([t, t + 5000, t + 10000], [1, 0, 0]) == 2500.0


@pytest.mark.parametrize("step, count", [(1000, 3), (1_000_000, 5)])
def test_simpsons_uniform_nanoseconds(epoch_ns, step, count):
    xs = [epoch_ns + i * step for i in range(count)]
    assert mh.simpsons(xs, [1] * count) == pytest.approx(step * (count - 1))


def test_simpsons_uneven_nanoseconds_rejected(epoch_ns):
    t = epoch_ns
    with pytest.raises(ValueError, match="evenly spaced"):
        mh.simpsons([t, t + 1100, t + 2000], [1, 1, 1])
