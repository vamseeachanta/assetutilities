import numpy as np
import pytest
from assetutilities.calculations.lifecycle_cost import (
    net_present_value,
    levelized_cost,
    annual_equivalent_cost,
    maintenance_cost_mtbf,
    marine_transport_cost,
    effective_transit_days,
    total_installed_cost,
)

class TestLifecycleCost:
    def test_net_present_value_happy_path(self):
        result = net_present_value(costs=[100.0, 110.0, 121.0], discount_rate=0.1)
        assert result == pytest.approx(300.0)

    def test_net_present_value_empty_list_is_refused(self):
        with pytest.raises(ValueError, match="^costs"):
            net_present_value(costs=[], discount_rate=0.1)

    def test_levelized_cost_happy_path(self):
        result = levelized_cost(costs=[100.0, 110.0], outputs=[10.0, 11.0], discount_rate=0.1)
        assert result == pytest.approx(10.0)

    def test_levelized_cost_zero_output_raises_error(self):
        with pytest.raises(ValueError, match="^outputs"):
            levelized_cost(costs=[100.0, 110.0], outputs=[0.0, 0.0], discount_rate=0.1)

    def test_annual_equivalent_cost_happy_path(self):
        result = annual_equivalent_cost(npv=1000.0, discount_rate=0.1, life_years=10)
        assert result == pytest.approx(162.745, rel=1e-3)

    def test_annual_equivalent_cost_zero_discount_is_npv_over_life(self):
        assert annual_equivalent_cost(npv=1000.0, discount_rate=0.0, life_years=10) == 100.0

    def test_maintenance_cost_mtbf_happy_path(self):
        result = maintenance_cost_mtbf(cost_per_event=5000.0, mtbf_years=5.0, years=20.0)
        assert result == 20000.0

    def test_marine_transport_cost_happy_path(self):
        result = marine_transport_cost(mobilization=10000.0, transit_day_rate=5000.0, transit_days=10.0, demobilization=5000.0)
        assert result == 65000.0

    def test_effective_transit_days_happy_path(self):
        result = effective_transit_days(nominal_days=10.0, downtime_fraction=0.2)
        assert result == 12.5

    def test_effective_transit_days_invalid_fraction_raises_error(self):
        with pytest.raises(ValueError, match="must be in \\[0, 1\\)"):
            effective_transit_days(nominal_days=10.0, downtime_fraction=1.0)

    def test_total_installed_cost_happy_path(self):
        result = total_installed_cost(equipment=1000.0, transport=200.0, installation=300.0, commissioning=100.0, contingency=50.0)
        assert result == 1650.0


def test_transport_with_int16_day_rate():
    total = marine_transport_cost(10_000, np.int16(20_000), np.int16(3), 5_000)
    assert total == 10_000 + 20_000 * 3 + 5_000


def test_installed_cost_with_int32_items():
    items = np.array(
        [1_500_000_000, 200_000_000, 400_000_000, 50_000_000, 150_000_000],
        dtype=np.int32,
    )
    assert total_installed_cost(*items) == 2_300_000_000


def test_unsigned_service_life_discounts_two_end_year_payments():
    payment = annual_equivalent_cost(1_000, 0.1, np.uint8(2))
    assert payment / 1.1 + payment / 1.1**2 == pytest.approx(1_000)


@pytest.mark.parametrize("costs", [None, {0: 1000, 1: 110}, {1000, 110}, b"12"])
def test_invalid_cost_stream(costs):
    with pytest.raises(ValueError, match="^costs"):
        net_present_value(costs, 0.1)


@pytest.mark.parametrize("outputs", [None, {0: 10, 1: 11}, frozenset([10, 11]), bytearray(b"12")])
def test_invalid_output_stream(outputs):
    with pytest.raises(ValueError, match="^outputs"):
        levelized_cost([100, 110], outputs, 0.1)


def test_maintenance_with_half_precision_event_cost():
    inputs = np.array([32_000, 2, 10], dtype=np.float16)
    assert float(maintenance_cost_mtbf(*inputs)) == 32_000 * (10 / 2)


def test_fractional_payment_count_is_invalid():
    with pytest.raises(ValueError, match="^life_years"):
        annual_equivalent_cost(1_000, 0, 2.5)


def test_annual_cost_documentation_distinguishes_recovery_factor():
    # NREL SAM Help (2024-12-12), p. 1038, capital recovery factor.
    assert "AEC = NPV * CRF" in annual_equivalent_cost.__doc__
    crf = 0.1 / (1 - 1.1**-2)
    assert annual_equivalent_cost(1_000, 0.1, 2) == pytest.approx(1_000 * crf)
