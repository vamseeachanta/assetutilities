# ABOUTME: Hand-worked synthetic bid tabs for calculations.bid_reconciliation (refs #380):
# ABOUTME: extension errors, scope gaps and modified z-score outliers.
import math

import pytest

from assetutilities.calculations.bid_reconciliation import (
    modified_z_scores,
    reconcile_bid_tab,
)

BOQ = {"A1": 100.0, "A2": 10.0}


def _quotes():
    return {
        "V1": {"A1": (10.0, 1000.0), "A2": (50.0, 500.0)},
        "V2": {"A1": (11.0, 1100.0), "A2": (52.0, 520.0)},
        "V3": {"A1": (12.0, 1200.0), "A2": (48.0, 480.0)},
        "V4": {"A1": (10.5, 1050.0), "A2": (51.0, 510.0)},
        "V5": {"A1": (40.0, 4000.0), "A2": (49.0, 490.0)},
    }


def test_modified_z_by_hand():
    # median 11, |dev| = 1, 0, 1, 0.5, 29 -> MAD 1; M = 0.6745 * dev
    z = modified_z_scores({"V1": 10.0, "V2": 11.0, "V3": 12.0, "V4": 10.5, "V5": 40.0})
    assert z["V2"] == 0.0
    assert z["V1"] == pytest.approx(-0.6745)
    assert z["V5"] == pytest.approx(0.6745 * 29)


def test_modified_z_zero_mad():
    z = modified_z_scores({"V1": 100.0, "V2": 100.0, "V3": 300.0})
    assert z["V1"] == 0.0 and z["V3"] == math.inf


def test_clean_tab_flags_only_the_outlier():
    result = reconcile_bid_tab(BOQ, _quotes())
    assert result["arithmetic"] == []
    assert result["scope_gaps"] == {}
    assert [(o["item"], o["vendor"]) for o in result["outliers"]] == [("A1", "V5")]
    assert result["totals"]["V1"] == pytest.approx(1500.0)


def test_extension_error_and_rounding_tolerance():
    quotes = _quotes()
    quotes["V2"]["A1"] = (11.0, 1010.0)  # 100 x 11 = 1100
    quotes["V3"]["A2"] = (48.0, 480.004)  # within the cent tolerance
    result = reconcile_bid_tab(BOQ, quotes)
    assert len(result["arithmetic"]) == 1
    error = result["arithmetic"][0]
    assert (error["vendor"], error["item"]) == ("V2", "A1")
    assert error["difference"] == pytest.approx(-90.0)


def test_scope_gaps_missing_and_extra():
    quotes = _quotes()
    del quotes["V1"]["A2"]
    quotes["V4"]["X9"] = (5.0, 5.0)
    result = reconcile_bid_tab(BOQ, quotes)
    assert result["scope_gaps"] == {
        "V1": {"missing": ["A2"], "extra": []},
        "V4": {"missing": [], "extra": ["X9"]},
    }
    assert result["totals"]["V4"] == pytest.approx(1565.0)  # extra lines still count


def test_two_bidders_give_no_outliers():
    result = reconcile_bid_tab(BOQ, {"V1": _quotes()["V1"], "V5": _quotes()["V5"]})
    assert result["outliers"] == []


@pytest.mark.parametrize(
    "boq, quotes, kwargs, field",
    [
        ({"A1": -1.0}, {}, {}, "boq['A1']"),
        ({"A1": True}, {}, {}, "boq['A1']"),
        (BOQ, {"V1": {"A1": (float("nan"), 1.0)}}, {}, "unit_rate"),
        (BOQ, {"V1": {"A1": (1.0, None)}}, {}, "extended_amount"),
        (BOQ, {"V1": {"A1": 5.0}}, {}, "quotes['V1']['A1']"),
        (BOQ, {}, {"z_limit": 0.0}, "z_limit"),
        (BOQ, {}, {"rel_tolerance": -0.1}, "rel_tolerance"),
    ],
)
def test_bad_input_names_the_field(boq, quotes, kwargs, field):
    with pytest.raises(ValueError, match=field.replace("[", r"\[").replace("]", r"\]")):
        reconcile_bid_tab(boq, quotes, **kwargs)


def test_modified_z_needs_two_rates():
    with pytest.raises(ValueError, match="rates"):
        modified_z_scores({"V1": 1.0})
