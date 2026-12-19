"""Refused inputs and hand-checked cases for the life-cycle cost functions (#273)."""

import pytest

from assetutilities.calculations.lifecycle_cost import (
    annual_equivalent_cost,
    levelized_cost,
    net_present_value,
)

NAN, INF = float("nan"), float("inf")


def test_hand_checked_cases():
    # 200 of cost over 20 of output, undiscounted.
    assert levelized_cost([100, 100], [10, 10], 0) == 10
    # 1000 * 0.1 / (1 - 1.1**-10) = 100 / 0.6144567 = 162.745
    assert annual_equivalent_cost(1000, 0.10, 10) == pytest.approx(162.745, abs=5e-4)


def test_zero_rate_is_the_limit():
    assert annual_equivalent_cost(1000, 0.0, 8) == 125.0
    # Series: (npv / n) * (1 + (n + 1) r / 2), so the step at zero is negligible.
    assert annual_equivalent_cost(1000, 1e-12, 8) == pytest.approx(125.0, rel=1e-11)


def test_negative_rate_above_minus_one_is_valid():
    # 100 + 100 / 0.5 = 300; the annuity over one year at -50 % is 300 * 0.5.
    assert net_present_value([100, 100], -0.5) == pytest.approx(300)
    assert annual_equivalent_cost(300, -0.5, 1) == pytest.approx(150)


@pytest.mark.parametrize("rate", [-1, -1.5, NAN, INF])
def test_rate_is_refused_by_every_function(rate):
    for call in (
        lambda: net_present_value([1, 2], rate),
        lambda: levelized_cost([1, 2], [1, 2], rate),
        lambda: annual_equivalent_cost(1, rate, 2),
    ):
        with pytest.raises(ValueError, match="^discount_rate"):
            call()


@pytest.mark.parametrize(
    "costs, outputs, rate, name",
    [
        ([], [], 0.1, "costs"),
        ([1], [], 0.1, "outputs"),
        ([1, 2], [1], 0.1, "outputs"),
        ([1], [1, 2], 0.1, "outputs"),
        ([1, 2], [0, 0], 0.1, "outputs"),
        ([1, 2], [1, -1], 0, "outputs"),
        ([NAN, 2], [1, 2], 0.1, "costs"),
        ([1, 2], [1, INF], 0.1, "outputs"),
    ],
)
def test_levelized_cost_refuses_bad_streams(costs, outputs, rate, name):
    with pytest.raises(ValueError, match=f"^{name}"):
        levelized_cost(costs, outputs, rate)


@pytest.mark.parametrize("costs", [[], [1, NAN], [INF]])
def test_net_present_value_refuses_bad_costs(costs):
    with pytest.raises(ValueError, match="^costs"):
        net_present_value(costs, 0.1)


@pytest.mark.parametrize("life", [0, -3, 0.5, NAN])
@pytest.mark.parametrize("rate", [0.0, 0.1])
def test_annual_equivalent_cost_refuses_short_life(life, rate):
    with pytest.raises(ValueError, match="^life_years"):
        annual_equivalent_cost(1000, rate, life)


def test_annual_equivalent_cost_refuses_non_finite_npv():
    with pytest.raises(ValueError, match="^npv"):
        annual_equivalent_cost(NAN, 0.1, 10)
