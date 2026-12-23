"""Discounting outside the float range raises ValueError, not ZeroDivisionError (#372)."""

import pytest

from assetutilities.calculations import lifecycle_cost as lc


@pytest.mark.parametrize(
    "call",
    [
        # 0.01**199 underflows to 0.0: was ZeroDivisionError.
        lambda: lc.net_present_value([1.0] * 200, -0.99),
        lambda: lc.levelized_cost([1.0] * 200, [1.0] * 200, -0.99),
        # (1e300)**2 overflows: was OverflowError.
        lambda: lc.net_present_value([1.0] * 3, 1e300),
        # 1e15 / 0.02**199 (subnormal) is inf: was returned as inf.
        lambda: lc.net_present_value([1e15] * 200, -0.98),
        # (1 + r)**-n = 100**200 overflows inside expm1: was OverflowError.
        lambda: lc.annual_equivalent_cost(100.0, -0.99, 200),
    ],
)
def test_out_of_float_range_refused_naming_rate(call):
    with pytest.raises(ValueError, match="^discount_rate"):
        call()


def test_ordinary_results_unchanged():
    # Hand values: 100 + 100/1.08 + 100/1.08**2 = 278.3264746227709.
    assert lc.net_present_value([100.0, 100.0, 100.0], 0.08) == pytest.approx(
        278.3264746227709, rel=1e-15
    )
    # Same arithmetic as before: the generator sum, term for term.
    costs, outputs, r = [50.0, 20.0, 20.0], [0.0, 10.0, 10.0], 0.05
    expected = sum(c / (1.0 + r) ** t for t, c in enumerate(costs)) / sum(
        q / (1.0 + r) ** t for t, q in enumerate(outputs)
    )
    assert lc.levelized_cost(costs, outputs, r) == expected
    # A rate near -1 over a short life still evaluates: 1 + 1/0.01 = 101.
    assert lc.net_present_value([1.0, 1.0], -0.99) == pytest.approx(101.0, rel=1e-12)
