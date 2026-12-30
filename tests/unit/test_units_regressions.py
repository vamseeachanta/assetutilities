# ABOUTME: Regression and branch tests for the units package.
# ABOUTME: Covers policy switches, display precision, unit_checked binding and flag parsing.

import numpy as np
import pytest
from assetutilities.units import TrackedQuantity, UnitSystemPolicy, unit_checked
from assetutilities.units.input_parser import parse_config_section, parse_config_value
from assetutilities.units.output_formatter import FormatTemplate, UnitFormatter


class TestPolicySwitches:
    """All four strict/auto_convert combinations for a value in the wrong unit."""

    @pytest.mark.parametrize("auto_convert", [True, False])
    def test_strict_always_raises(self, auto_convert):
        policy = UnitSystemPolicy("SI", strict=True, auto_convert=auto_convert)
        with pytest.raises(ValueError, match="expected 'm' for 'length', got 'millimeter'"):
            policy.enforce(TrackedQuantity(1000, "mm"), "length")
        matching = TrackedQuantity(1, "m")
        assert policy.enforce(matching, "length") is matching

    def test_auto_convert_converts(self):
        result = UnitSystemPolicy("SI").enforce(TrackedQuantity(1000, "mm"), "length")
        assert (result.magnitude, str(result.units)) == (pytest.approx(1.0), "meter")

    def test_neither_switch_returns_the_value_unchanged_with_a_warning(self):
        from loguru import logger

        messages = []
        sink = logger.add(lambda message: messages.append(str(message)), level="WARNING")
        try:
            value = TrackedQuantity(1000, "mm")
            policy = UnitSystemPolicy("SI", auto_convert=False)
            assert policy.enforce(value, "length") is value
        finally:
            logger.remove(sink)
        assert len(messages) == 1
        assert "expected 'm' for 'length', got 'millimeter'" in messages[0]


class TestFormatPrecision:
    @pytest.mark.parametrize(
        ("options", "expected"),
        [
            ({}, "12.3457 meter"),
            ({"precision": 2}, "12.35 meter"),
            ({"precision": 0}, "12 meter"),
            ({"precision": 1, "target_unit": "cm"}, "1234.6 centimeter"),
            ({"precision": 2, "template": FormatTemplate(precision=3)}, "12.346 meter"),
        ],
    )
    def test_decimal_places(self, options, expected):
        quantity = TrackedQuantity(12.34567, "m")
        assert UnitFormatter().format_quantity(quantity, **options) == expected

    def test_registered_template_wins_over_precision(self):
        formatter = UnitFormatter()
        formatter.register_template("length", FormatTemplate(precision=1, suffix=" (OD)"))
        text = formatter.format_quantity(TrackedQuantity(12.34567, "m"), precision=3)
        assert text == "12.3 meter (OD)"

    def test_arrays(self):
        quantity = TrackedQuantity(np.array([1.0, 2.5]), "Pa")
        formatter = UnitFormatter()
        assert formatter.format_quantity(quantity, precision=1) == "[1.0 2.5] pascal"
        scientific = FormatTemplate(precision=1, notation="scientific")
        text = formatter.format_quantity(quantity, template=scientific)
        assert text == "[1.0e+00 2.5e+00] pascal"


class TestUnitCheckedBinding:
    def test_variadic_arguments_are_passed_through(self):
        @unit_checked(a="m")
        def collect(a, *rest, **options):
            return a, rest, options

        value = TrackedQuantity(100, "cm")
        assert collect(value, 5, 6, k=2) == (pytest.approx(1.0), (5, 6), {"k": 2})

    def test_positional_only_and_default_arguments(self):
        @unit_checked(a="m", b="m", _return="m")
        def total(a, /, b=2.0, *, scale=1.0):
            return (a + b) * scale

        assert total(TrackedQuantity(100, "cm"), scale=2.0).magnitude == pytest.approx(6.0)
        assert total(1.0) == 3.0

    def test_dimensionless_value_without_a_declared_unit_keeps_its_provenance(self):
        @unit_checked(_return="dimensionless")
        def double(a):
            return 2 * a

        result = double(TrackedQuantity(300, "percent", source="survey"))
        assert result.magnitude == 6
        assert result.provenance[0].source == "survey"


class TestFlagsAreNotQuantities:
    def test_bool_is_returned_unchanged(self):
        assert parse_config_value(True, "temperature") is True
        assert parse_config_value(False, "anything", explicit_unit="m") is False
        section = parse_config_section({"pressure": True, "length": 2})
        assert section["pressure"] is True
        assert section["length"].magnitude == 2


class TestQuantityEdges:
    def test_compatibility_with_raw_pint_quantities(self):
        length = TrackedQuantity(1, "m")
        assert length.is_compatible(TrackedQuantity(1, "ft")._quantity)
        assert not length.is_compatible(TrackedQuantity(1, "s")._quantity)

    def test_array_serialisation_round_trip(self):
        data = TrackedQuantity(np.array([1.0, 2.0]), "m").to_dict()
        assert data["magnitude"] == [1.0, 2.0]
        restored = TrackedQuantity.from_dict(data)
        assert restored.magnitude.tolist() == [1.0, 2.0]
        assert str(restored.units) == "meter"


def test_unit_names_are_read_with_the_registry_of_the_quantity():
    import pint

    registry = pint.UnitRegistry()
    registry.define("widget_length = 3 * meter")
    quantity = TrackedQuantity(1, "widget_length", registry=registry)
    assert quantity.is_compatible("widget_length")
    assert quantity.is_compatible("ft")
    assert not quantity.is_compatible("kg")
    quantity.check_dimensions("widget_length")
    with pytest.raises(ValueError, match="Dimension mismatch"):
        quantity.check_dimensions("kg")
