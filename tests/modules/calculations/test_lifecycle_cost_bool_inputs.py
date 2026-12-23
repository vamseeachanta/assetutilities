"""discount_rate and npv refuse booleans, None and strings (#371)."""

import pytest

from assetutilities.calculations import lifecycle_cost as lc

BAD = [True, False, None, "0.08"]


@pytest.mark.parametrize("bad", BAD)
def test_net_present_value_rate(bad):
    with pytest.raises(ValueError, match="^discount_rate"):
        lc.net_present_value([100.0, 100.0], bad)


@pytest.mark.parametrize("bad", BAD)
def test_levelized_cost_rate(bad):
    with pytest.raises(ValueError, match="^discount_rate"):
        lc.levelized_cost([100.0], [1.0], bad)


@pytest.mark.parametrize("bad", BAD)
def test_annual_equivalent_cost_rate(bad):
    with pytest.raises(ValueError, match="^discount_rate"):
        lc.annual_equivalent_cost(1000.0, bad, 5)


@pytest.mark.parametrize("bad", BAD)
def test_annual_equivalent_cost_npv(bad):
    with pytest.raises(ValueError, match="^npv"):
        lc.annual_equivalent_cost(bad, 0.1, 5)


def test_valid_inputs_unchanged():
    # 100 + 100 / 1.1 = 190.909090...
    assert lc.net_present_value([100.0, 100.0], 0.1) == pytest.approx(190.9090909090909, rel=1e-15)
    assert lc.net_present_value([100.0, 100.0], 0) == 200.0
    # 1000 * 0.1 / (1 - 1.1**-5) = 263.7974807947...
    assert lc.annual_equivalent_cost(1000, 0.1, 5) == pytest.approx(263.79748079474535, rel=1e-12)
