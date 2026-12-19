# ABOUTME: Reflected, unary, power and comparison operators of TrackedQuantity (#259).
# ABOUTME: Values are checked against hand calculation; every new value extends the history.

import copy
import operator

import numpy as np
import pytest
from assetutilities.units import TrackedQuantity, UnitMismatchError, get_registry


@pytest.fixture
def two_m():
    return TrackedQuantity(2.0, "m", source="drawing")


def operations(quantity):
    return [entry.operation for entry in quantity.provenance]


class TestNewValues:
    """Each operation gives a tracked value and adds one step to the history."""

    @pytest.mark.parametrize(
        ("calculate", "value", "unit", "step"),
        [
            (lambda q: 3 * q, 6.0, "meter", "multiply"),
            (lambda q: np.float64(3) * q, 6.0, "meter", "multiply"),
            (lambda q: 3 / q, 1.5, "1 / meter", "divide"),
            (lambda q: -q, -2.0, "meter", "negate"),
            (lambda q: abs(-2 * q), 4.0, "meter", "absolute"),
            (lambda q: q**3, 8.0, "meter ** 3", "power"),
            (lambda q: q**0.5, 2.0**0.5, "meter ** 0.5", "power"),
            (lambda q: 0 + q, 2.0, "meter", "add"),
            (lambda q: 0 - q, -2.0, "meter", "subtract"),
        ],
    )
    def test_value_unit_and_history(self, two_m, calculate, value, unit, step):
        result = calculate(two_m)
        assert isinstance(result, TrackedQuantity)
        assert result.magnitude == pytest.approx(value)
        assert str(result.units) == unit
        assert result.provenance[0].source == "drawing"
        assert operations(result)[-1] == step
        assert operations(two_m) == ["created"]

    def test_numbers_on_the_left_of_a_dimensionless_value(self):
        ratio = TrackedQuantity(0.25, "")
        assert (1 - ratio).magnitude == 0.75
        assert (1 + ratio).magnitude == 1.25

    def test_sum_of_a_list(self, two_m):
        total = sum([two_m, TrackedQuantity(50.0, "cm")])
        assert total.magnitude == 2.5
        assert str(total.units) == "meter"

    def test_array_on_the_left_gives_one_tracked_array(self, two_m):
        result = np.array([1.0, 2.0]) * two_m
        assert isinstance(result, TrackedQuantity)
        assert result.magnitude.tolist() == [2.0, 4.0]

    def test_pint_quantity_on_the_left_keeps_the_history(self, two_m):
        width = get_registry().Quantity(3.0, "m")
        for result, value in [
            (width * two_m, 6.0),
            (width / two_m, 1.5),
            (width + two_m, 5.0),
            (width - two_m, 1.0),
        ]:
            assert isinstance(result, TrackedQuantity)
            assert result.magnitude == value
            assert operations(result)[0] == "created"

    def test_exponent_can_be_a_dimensionless_quantity(self, two_m):
        result = two_m ** TrackedQuantity(2, "", source="table")
        assert result.magnitude == 4.0
        assert [entry.source for entry in result.provenance] == ["drawing", "table", ""]


class TestEquality:
    @pytest.mark.parametrize(
        ("other", "expected"),
        [
            (TrackedQuantity(2.0, "m"), True),
            (TrackedQuantity(200.0, "cm"), True),
            (TrackedQuantity(3.0, "m"), False),
            (TrackedQuantity(2.0, "s"), False),
            (get_registry().Quantity(200.0, "cm"), True),
            (2.0, False),
            ("2.0 meter", False),
            (None, False),
        ],
    )
    def test_compares_the_value_with_its_unit(self, two_m, other, expected):
        assert (two_m == other) is expected
        assert (other == two_m) is expected
        assert (two_m != other) is not expected

    def test_history_does_not_count(self, two_m):
        assert two_m.to("cm").to("m") == two_m
        assert copy.deepcopy(two_m) == two_m

    def test_dimensionless_value_equals_a_number(self):
        assert TrackedQuantity(0.5, "") == 0.5

    def test_arrays_compare_element_by_element(self):
        pair = TrackedQuantity([1.0, 2.0], "m")
        assert (pair == TrackedQuantity([100.0, 300.0], "cm")).tolist() == [True, False]
        assert (pair != TrackedQuantity([100.0, 300.0], "cm")).tolist() == [False, True]

    def test_no_hash(self, two_m):
        """Equal values in different units cannot promise equal hashes."""
        with pytest.raises(TypeError, match="unhashable"):
            hash(two_m)


class TestOrder:
    def test_converts_units(self, two_m):
        longer = TrackedQuantity(300.0, "cm")
        assert two_m < longer
        assert two_m <= longer
        assert longer > two_m
        assert longer >= two_m
        assert two_m <= TrackedQuantity(200.0, "cm")
        assert not two_m < TrackedQuantity(200.0, "cm")
        assert max([two_m, longer]) is longer
        assert get_registry().Quantity(1.0, "m") < two_m

    def test_zero_needs_no_unit(self, two_m):
        assert two_m > 0
        assert 0 < two_m


class TestClearErrors:
    @pytest.mark.parametrize(
        ("calculate", "message"),
        [
            (lambda q: q < TrackedQuantity(1.0, "s"), "Cannot compare 'meter' and 'second'"),
            (lambda q: q < 5, "Cannot compare 'meter' and '5'"),
            (lambda q: 5 + q, "Cannot add '5' and 'meter'"),
            (lambda q: 5 - q, "Cannot subtract '5' and 'meter'"),
            (lambda q: 2 ** q, None),
            (lambda q: q ** TrackedQuantity(2.0, "m"), "Cannot power 'meter' and 'meter'"),
        ],
    )
    def test_dimension_mismatch(self, two_m, calculate, message):
        if message is None:
            with pytest.raises(TypeError, match="unsupported operand"):
                calculate(two_m)
        else:
            with pytest.raises(UnitMismatchError, match=message):
                calculate(two_m)

    @pytest.mark.parametrize("compare", [operator.lt, operator.ge])
    @pytest.mark.parametrize("other", ["2 m", None])
    def test_order_needs_a_quantity(self, two_m, compare, other):
        with pytest.raises(TypeError, match="not supported between"):
            compare(two_m, other)

    @pytest.mark.parametrize("calculate", [lambda q: "a" * q, lambda q: None / q])
    def test_left_operand_must_be_a_number(self, two_m, calculate):
        with pytest.raises(TypeError):
            calculate(two_m)
