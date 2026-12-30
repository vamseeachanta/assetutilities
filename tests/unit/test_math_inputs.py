"""Non-finite table entries cannot disappear behind clamping or interval tests."""

import math

import numpy as np
import pytest

from assetutilities import math_helpers as mh

NONFINITE = (math.nan, math.inf, -math.inf)


@pytest.mark.parametrize("bad", NONFINITE)
@pytest.mark.parametrize("name", ["x", "x0", "x1", "y0", "y1"])
@pytest.mark.parametrize("fn", [mh.linear_interp, mh.log_linear_interp])
def test_interpolation(fn, name, bad):
    args = {"x": 2, "x0": 1, "x1": 3, "y0": 2, "y1": 6}
    args[name] = bad
    with pytest.raises(ValueError) as exc:
        fn(**args)
    assert name in str(exc.value) and str(bad) in str(exc.value) and "finite" in str(exc.value)


@pytest.mark.parametrize("bad", NONFINITE)
@pytest.mark.parametrize("fn", [mh.table_interp_1d, mh.trapezoidal, mh.simpsons])
@pytest.mark.parametrize("name", ["xs", "ys"])
def test_full_table(fn, name, bad):
    args = {"xs": [0, 1, 2], "ys": [2, 4, 6]}
    args[name][1] = bad
    if fn == mh.table_interp_1d:
        args["x"] = -1  # Even an endpoint lookup must validate the rest.
    with pytest.raises(ValueError) as exc:
        fn(**args)
    assert f"{name}[1]" in str(exc.value) and str(bad) in str(exc.value)


@pytest.mark.parametrize("bad", [math.inf, -math.inf])
def test_infinite_query(bad):
    with pytest.raises(ValueError, match="x.*finite.*inf"):
        mh.table_interp_1d(bad, [0, 1], [2, 4])


@pytest.mark.parametrize("bad", [np.ma.masked, np.complex128(complex(math.nan, 1))])
def test_table_query_cannot_be_coerced_to_nan(bad):
    with pytest.raises(ValueError, match="x"):
        mh.table_interp_1d(bad, [0, 1], [2, 4])


@pytest.mark.parametrize("bad", [math.nan, np.bool_(True), "false"])
def test_interpolation_requires_boolean_extrapolation(bad):
    with pytest.raises(ValueError, match="allow_extrapolation"):
        mh.linear_interp(2, 1, 2, 3, 6, allow_extrapolation=bad)


@pytest.mark.parametrize("bad", [math.nan, np.bool_(True), "false"])
def test_coordinate_requires_boolean_positive_flag(bad):
    with pytest.raises(ValueError, match="positive"):
        mh._coordinate("x", 2, positive=bad)


@pytest.mark.parametrize("bad", NONFINITE)
@pytest.mark.parametrize("name", ["od_m", "wt_m"])
@pytest.mark.parametrize(
    "fn", [mh.pipe_cross_section_area, mh.pipe_moment_of_inertia, mh.pipe_section_modulus]
)
def test_pipe(fn, name, bad):
    args = {"od_m": 4, "wt_m": 1}
    args[name] = bad
    with pytest.raises(ValueError) as exc:
        fn(**args)
    assert name in str(exc.value) and str(bad) in str(exc.value)


def test_boundaries():
    with pytest.raises(ValueError, match="y1.*positive.*-2"):
        mh.log_linear_interp(2, 1, 1, 3, -2)
    with pytest.raises(ValueError, match="x.*finite"):
        mh.table_interp_1d(np.float32(math.nan), [0, 1], [2, 4])
    assert mh.table_interp_1d(-1, [-2, 0], [-4, 0]) == -2
    # Annulus with radii 2 and 1.
    assert mh.pipe_cross_section_area(4, 1) == pytest.approx(3 * math.pi)
    assert mh.pipe_moment_of_inertia(4, 1) == pytest.approx(15 * math.pi / 4)
    assert mh.pipe_section_modulus(4, 1) == pytest.approx(15 * math.pi / 8)
