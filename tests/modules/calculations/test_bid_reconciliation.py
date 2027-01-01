# ABOUTME: Hand-worked synthetic bid tabs for calculations.bid_reconciliation (refs #380):
# ABOUTME: extension errors, scope gaps and modified z-score outliers.
import math
from fractions import Fraction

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


def _line(quantity, rate, amount):
    return reconcile_bid_tab({"A": quantity}, {"V": {"A": (rate, amount)}})


def _tab(*rates, **kwargs):
    return reconcile_bid_tab(
        {"A": 1}, {str(i): {"A": (x, x)} for i, x in enumerate(rates)}, **kwargs
    )


@pytest.mark.parametrize(
    "rate, amount, flagged",
    [
        # 1 x 1.00 = 1.00; allowed max(0.01, 0.005 x 1) = 0.01
        (1.00, 1.01, False),
        (1.00, 0.99, False),
        (1.00, 1.0101, True),
        # 1 x 6 = 6; allowed max(0.01, 0.005 x 6) = 0.03
        (6.0, 6.03, False),
        (6.0, 5.97, False),
        (6.0, 6.0301, True),
    ],
)
def test_extension_error_exactly_at_the_limit_is_allowed(rate, amount, flagged):
    errors = _line(1, rate, amount)["arithmetic"]
    assert bool(errors) is flagged
    if flagged:
        assert errors[0]["difference"] == pytest.approx(amount - rate)


def test_outlier_cutoff_is_strict():
    # median 32.16; |dev| = 13.49, 0, 70 -> MAD 13.49; 0.6745 x 70 / 13.49 = 3.5
    assert _tab(18.67, 32.16, 102.16)["outliers"] == []
    # 102.17: 0.6745 x 70.01 / 13.49 = 47.221745 / 13.49 = 3.5005 > 3.5
    outliers = _tab(18.67, 32.16, 102.17)["outliers"]
    assert [o["vendor"] for o in outliers] == ["2"]
    assert outliers[0]["z_score"] == pytest.approx(3.5005)


def test_overflowing_extension_is_not_cleared():
    # expected 2 x 1e308 = 2e308 against a quoted 0: an error beyond float range
    with pytest.raises(ValueError, match=r"quotes\['V'\]\['A'\] quantity"):
        _line(2, 1e308, 0.0)


def test_rates_near_the_float_limit_still_flag():
    # median (1e308 + 1e308) / 2 = 1e308; |dev| = 0, 0, 0, 5e307 -> MAD 0
    outliers = _tab(1e308, 1e308, 1e308, 1.5e308)["outliers"]
    assert [(o["vendor"], o["z_score"]) for o in outliers] == [("3", math.inf)]


def _total(*amounts):
    return reconcile_bid_tab(
        {str(i): 1 for i in range(len(amounts))},
        {"V": {str(i): (x, x) for i, x in enumerate(amounts)}},
    )["totals"]["V"]


def test_vendor_total_is_exact_and_representable():
    assert _total(1e16, 1.0, -1e16) == 1.0  # 1e16 + 1 - 1e16 = 1
    with pytest.raises(ValueError, match=r"totals\['V'\]"):
        _total(1e308, 1e308)  # 2e308 is beyond float range


def test_two_quotes_follow_a_custom_limit():
    # median 25; |dev| = 15, 15 -> MAD 15; M = -0.6745, +0.6745
    outliers = _tab(10.0, 40.0, z_limit=0.5)["outliers"]
    assert [(o["vendor"], o["z_score"]) for o in outliers] == [
        ("0", pytest.approx(-0.6745)),
        ("1", pytest.approx(0.6745)),
    ]
    assert _tab(10.0, 40.0)["outliers"] == []  # default 3.5


N = 2**53  # 9007199254740992: N and N + 1 are the same float, but distinct integers


def test_integer_inputs_are_kept_exact():
    # A: 1 x N against N + 1 -> over by 1 > 0.01; total (N + 1) - N = 1
    result = reconcile_bid_tab({"A": 1, "B": 1},
                               {"V": {"A": (N, N + 1), "B": (-N, -N)}}, rel_tolerance=0)
    assert result["totals"] == {"V": 1.0}
    assert [(e["item"], e["quoted"], e["expected"], e["difference"])
            for e in result["arithmetic"]] == [("A", N + 1, float(N), 1.0)]
    # rates N, N, N + 1: median N, |dev| 0, 0, 1 -> MAD 0, the third scores +inf
    outliers = _tab(N, N, N + 1)["outliers"]
    assert [(o["vendor"], o["unit_rate"], o["z_score"]) for o in outliers] == [
        ("2", N + 1, math.inf)]
    assert modified_z_scores({"a": N, "b": N, "c": N + 1})["c"] == math.inf


def test_nonzero_value_below_the_float_range_raises():
    # expected 1e-200 x 1e-200 = 1e-400: nonzero, but it would print as 0.0
    with pytest.raises(ValueError, match=r"quotes\['V'\]\['A'\] quantity × unit_rate"):
        reconcile_bid_tab({"A": 1e-200}, {"V": {"A": (1e-200, 0.0)}}, abs_tolerance=0)


def test_total_just_above_the_float_maximum_raises():
    # 1.7976931348623157e308 + 1e292 = 1.7976931348623158e308 as written, above
    # the largest float (2 - 2**-52) x 2**1023 = 1.797693134862315708...e308
    m = 1.7976931348623157e308
    with pytest.raises(ValueError, match=r"totals\['V'\]"):
        reconcile_bid_tab({"A": 1, "B": 1}, {"V": {"A": (m, m), "B": (1e292, 1e292)}})
    assert _total(m, 0.0) == m  # the maximum itself is still accepted


@pytest.mark.parametrize(
    "boq, quotes, field",
    [
        ({"A": 10**400}, {}, "boq['A']"),
        ({"A": 1}, {"V": {"A": (1, -(10**400))}}, "extended_amount"),
        ({"A": 1}, {"V": {"A": (Fraction(1, 10**400), 0)}}, "unit_rate"),
    ],
)
def test_input_beyond_the_float_range_names_the_field(boq, quotes, field):
    with pytest.raises(ValueError, match=field.replace("[", r"\[").replace("]", r"\]")):
        reconcile_bid_tab(boq, quotes)


def test_integral_results_are_not_rounded_by_the_float():
    # n + 1 = 9007199254740993 has no float; 1 x n and 1 x 1 extend correctly
    totals = reconcile_bid_tab({"A": 1, "B": 1}, {"V": {"A": (N, N), "B": (1, 1)}})["totals"]
    assert totals == {"V": N + 1} and isinstance(totals["V"], int)
    # 1 x (n + 1) = n + 1 expected against n quoted: difference n - (n + 1) = -1
    (entry,) = reconcile_bid_tab({"A": 1}, {"V": {"A": (N + 1, N)}},
                                 rel_tolerance=0)["arithmetic"]
    assert (entry["quoted"], entry["expected"], entry["difference"]) == (N, N + 1, -1)
    assert entry["quoted"] - entry["expected"] == entry["difference"]
    assert isinstance(entry["expected"], int)
    # a value a float holds exactly is still reported as a float
    assert _total(1500, 0) == 1500.0 and isinstance(_total(1500, 0), float)


def test_nonzero_score_below_the_float_range_names_the_vendor():
    # median 0; |dev| 2e200, 1e200, 0, 1e-200, 1e200 -> MAD 1e200;
    # D: 0.6745 x 1e-200 / 1e200 = 6.745e-401, below 2**-1074 (about 4.94e-324)
    rates = {"A": -2e200, "B": -1e200, "C": 0, "D": 1e-200, "E": 1e200}
    with pytest.raises(ValueError, match=r"z-score of rates\['D'\]"):
        modified_z_scores(rates)
    # the outlier check compares exactly and only converts flagged scores
    # (largest |M| is 0.6745 x 2 = 1.349 for A), so the tab still reconciles
    boq = {"X": 1}
    quotes = {v: {"X": (r, r)} for v, r in rates.items()}
    assert reconcile_bid_tab(boq, quotes)["outliers"] == []


def test_fraction_with_numpy_integer_parts():
    np = pytest.importorskip("numpy")
    # 3 x 1/3 = 1 exactly, so no extension error and the total is 1
    rate = Fraction(np.int64(1), np.int64(3))
    result = reconcile_bid_tab({"A": 3}, {"V": {"A": (rate, 1)}})
    assert result["arithmetic"] == [] and result["totals"] == {"V": 1.0}


def test_whole_integer_results_match_the_exact_value():
    # 1e18 + 100 lies between floats 1e18 + 0 and 1e18 + 128 (spacing 2**7);
    # the nearest is 1e18 + 128, whose shortest form 1.0000000000000001e18 hides it
    n = 10**18 + 100
    total = reconcile_bid_tab({"A": 1, "B": 1},
                              {"V": {"A": (10**18, 10**18), "B": (100, 100)}})["totals"]["V"]
    assert total == n and isinstance(total, int)
    # 1 x n expected against n - 1 quoted: difference -1, and quoted - expected agrees
    (entry,) = reconcile_bid_tab({"A": 1}, {"V": {"A": (n, n - 1)}},
                                 rel_tolerance=0)["arithmetic"]
    assert (entry["expected"], entry["difference"]) == (n, -1)
    assert entry["quoted"] - entry["expected"] == entry["difference"]
    # 0 quoted against 1 x n: difference -n exactly
    (entry,) = reconcile_bid_tab({"A": 1}, {"V": {"A": (n, 0)}})["arithmetic"]
    assert entry["difference"] == -n
    # float inputs still give floats: 1e18 + 100.0 reads as 1000000000000000100
    # but is reported as the nearest float, not turned into an int
    total = _total(1e18, 100.0)
    assert isinstance(total, float) and total == float(n)


def test_score_beyond_the_float_range_is_infinite():
    # median 0.1, |dev| 0.1, 0, ~1e308 -> MAD 0.1;
    # C: 0.6745 x (1e308 - 0.1) / 0.1 = 6.745e308 - 0.6745 > float max -> +inf
    rates = {"A": 0, "B": 0.1, "C": 1e308}
    scores = modified_z_scores(rates)
    assert scores == {"A": pytest.approx(-0.6745), "B": 0.0, "C": math.inf}
    mirror = modified_z_scores({v: -x for v, x in rates.items()})
    assert mirror["C"] == -math.inf
    quotes = {v: {"X": (x, x)} for v, x in rates.items()}
    outliers = reconcile_bid_tab({"X": 1}, quotes)["outliers"]
    assert [(o["vendor"], o["z_score"]) for o in outliers] == [("C", math.inf)]


def _errors(rate, amount):
    return reconcile_bid_tab({"X": 1}, {"V": {"X": (rate, amount)}},
                             rel_tolerance=0)["arithmetic"]


def test_reported_expected_amount_reads_back_as_itself():
    # n = 1e18 + 128 = 128 x 7812500000000001 is a float, but its shortest form
    # 1.0000000000000001e18 reads as 1e18 + 100, which is 28 below n
    n = 10**18 + 128
    (entry,) = _errors(n, 0)
    t = entry["expected"]
    assert t == n and isinstance(t, int)
    assert _errors(n, t) == []  # quoting the reported amount passes
    (entry,) = _errors(n - 28, t)  # n - (n - 28) = +28 > 0.01
    assert (entry["expected"], entry["difference"]) == (n - 28, 28)


@pytest.mark.parametrize("zero", [0, 0.0])
def test_a_float_line_does_not_round_an_integer_total(zero):
    # 2**53 + 1 + 0 = 9007199254740993; the float would be 2**53 (tie rounds down)
    n = 2**53 + 1
    result = reconcile_bid_tab({"A": 1, "B": 1},
                               {"V": {"A": (n, n), "B": (zero, zero)}})
    assert result == {"totals": {"V": n}, "arithmetic": [],
                      "scope_gaps": {}, "outliers": []}
    assert isinstance(result["totals"]["V"], int)
    # 1.0 x n expected against n - 1 quoted: difference -1, not 0
    (entry,) = reconcile_bid_tab({"X": 1.0}, {"V": {"X": (n, n - 1)}},
                                 rel_tolerance=0)["arithmetic"]
    assert (entry["expected"], entry["difference"]) == (n, -1)
    assert entry["quoted"] - entry["expected"] == entry["difference"]


def test_float32_rates_keep_shortest_decimal_for_outliers():
    np = pytest.importorskip("numpy")
    rates = dict(zip("XYZ", np.array([49999.99, 50000, 50000.06], dtype=np.float32)))
    # Iglewicz and Hoaglin (1993), median 50000, MAD 0.01, 0.6745 * 6.
    assert modified_z_scores(rates)["Z"] == 4.047
    quotes = {v: {"A": (r, r)} for v, r in rates.items()}
    outlier, = reconcile_bid_tab({"A": 1}, quotes)["outliers"]
    assert (outlier["vendor"], outlier["z_score"]) == ("Z", 4.047)


@pytest.mark.parametrize("call, field", [
    (lambda: modified_z_scores(None), "rates"),
    (lambda: reconcile_bid_tab(None, {}), "boq"),
    (lambda: reconcile_bid_tab(BOQ, None), "quotes"),
    (lambda: reconcile_bid_tab(BOQ, {"X": None}), r"quotes\['X'\]"),
])
def test_missing_mapping_names_field(call, field):
    with pytest.raises(ValueError, match="^" + field):
        call()


@pytest.mark.parametrize("days", [2, "NaT"])
def test_duration_is_not_a_quantity(days):
    np = pytest.importorskip("numpy")
    with pytest.raises(ValueError, match=r"^boq\['A'\]"):
        reconcile_bid_tab({"A": np.timedelta64(days, "D")}, {"X": {"A": (2, 4)}})


@pytest.mark.parametrize("boq, quotes, field", [
    ({"A": 1, 2: 4}, {"X": {}}, r"boq\[2\]"),
    ({}, {"X": {"A": (1, 1), 2: (4, 4)}}, r"quotes\['X'\]\[2\]"),
])
def test_non_string_item_code_names_field(boq, quotes, field):
    with pytest.raises(ValueError, match="^" + field):
        reconcile_bid_tab(boq, quotes)
