# ABOUTME: Multi-vendor bid-tab reconciliation: extension arithmetic, scope gaps and
# ABOUTME: unit-rate outliers by modified z-score (Iglewicz and Hoaglin, 1993). Refs #380.
"""Check a bid tab against its bill of quantities (first slice of #380).

A bid tab holds, for each vendor, a unit rate and an extended amount for each
bill-of-quantities (BOQ) item. :func:`reconcile_bid_tab` reports three kinds
of defect:

- **arithmetic**: the extended amount is not quantity × unit rate;
- **scope gap**: a BOQ item the vendor did not price, or priced but is not
  in the BOQ;
- **outlier**: a unit rate far from the other vendors' rates for that item,
  by the modified z-score of Iglewicz and Hoaglin (1993).

All amounts are in one currency (for example USD). Nothing is converted.

Every comparison and sum is exact decimal arithmetic on the numbers as
written (each float's shortest decimal form, so 1.01 is 1.01, not the nearest
binary fraction; integers and fractions keep their exact value, so 2**53 + 1
is not rounded to 2**53). A quote exactly at a tolerance or at the z-score
limit is therefore accepted, and no intermediate result can overflow. An input
or reported value whose exact magnitude is above the largest float, or that is
nonzero but would convert to zero, raises ``ValueError`` naming it. A reported
amount is a float, except that a whole result with at least one integer or
fraction input, which the nearest float would change in value or in its
shortest decimal (2**53 + 1, 10**18 + 100, or 10**18 + 128, which prints as
1.0000000000000001e+18), is returned as an exact ``int``.
"""
from __future__ import annotations

import math
import numbers
import statistics
import sys
from fractions import Fraction
from typing import Mapping

from assetutilities.calculations import _checks

# Iglewicz and Hoaglin (1993): 0.6745 is the 0.75 quantile of the standard
# normal distribution; |M| > 3.5 is their suggested outlier limit.
_MAD_SCALE = 0.6745
DEFAULT_Z_LIMIT = 3.5


# The largest finite float, (2 - 2**-52) x 2**1023, as an exact fraction.
_FLOAT_MAX = Fraction(sys.float_info.max)


def _exact(number: float) -> Fraction:
    """The decimal value of a finite float as written (its shortest repr), exactly."""
    return Fraction(repr(float(number)))


def _as_float(name: str, value: Fraction) -> float:
    """``value`` as a float, or ValueError naming it when it is beyond the float range.

    The exact value is compared with the largest float before conversion, so a
    value just above the maximum is not rounded down to it; a nonzero value
    that would convert to zero is refused as well.
    """
    if abs(value) > _FLOAT_MAX:
        raise ValueError(f"{name} is beyond the floating-point range (about ±1.8e308)")
    number = float(value)
    if number == 0.0 and value != 0:
        raise ValueError(f"{name} is nonzero but below the floating-point range "
                         "(about 4.9e-324), so it would read as zero")
    return number


def _is_exact(value: object) -> bool:
    """True for an integer or fraction input (kept exact), False for a float."""
    return isinstance(value, numbers.Rational) and not isinstance(value, bool)


def _report(name: str, value: Fraction, *inputs: object):
    """A reported amount: a float, or an int when it is whole, at least one input
    it comes from is an integer or fraction, and the float would change it.

    The float changes the value when either its exact binary value or its
    shortest decimal (the reading used for float inputs) differs, so a
    reported amount fed back in reads as itself. A result only from float
    inputs stays a float (the nearest one), so float callers get floats back.
    """
    number = _as_float(name, value)
    if (value.denominator == 1 and any(_is_exact(x) for x in inputs)
            and (Fraction(number) != value or _exact(number) != value)):
        return int(value)
    return number


def _exact_input(name: str, value: object, check=_checks.require_finite) -> Fraction:
    """A validated input as an exact Fraction, naming ``name`` on refusal.

    Integers and fractions keep their exact value (2**53 + 1 is not rounded
    to 2**53); any other number is checked by ``check`` and taken at its
    shortest decimal form. A value beyond the float range raises.
    """
    kind = getattr(getattr(value, "dtype", None), "kind", None)
    # NumPy durations can register as integers. Let the shared check refuse them.
    if kind not in ("m", "M") and _is_exact(value):
        # Python ints, so fixed-width parts (numpy.int64) cannot overflow later
        exact = Fraction(int(value.numerator), int(value.denominator))
        _as_float(name, exact)  # range first, so ``check`` cannot overflow
        check(name, value)
        return exact
    number = check(name, value)
    # Widening a NumPy scalar changes its shortest decimal representation.
    return Fraction(str(value)) if kind == "f" else _exact(number)


def _scores(values: Mapping[str, Fraction]) -> dict:
    """Exact modified z-score by vendor, as Fraction, or ±inf when MAD is zero."""
    median = statistics.median(values.values())
    mad = statistics.median(abs(x - median) for x in values.values())
    if mad == 0:
        return {v: Fraction(0) if x == median else (math.inf if x > median else -math.inf)
                for v, x in values.items()}
    scale = _exact(_MAD_SCALE)
    return {v: scale * (x - median) / mad for v, x in values.items()}


def _score_float(name: str, score) -> float:
    """An exact score as a float; ±inf when it is beyond the float range.

    A nonzero score too small to be a nonzero float raises ValueError naming it.
    """
    if abs(score) > _FLOAT_MAX:  # exact; also true for the ±inf of a zero MAD
        return math.inf if score > 0 else -math.inf
    return _as_float(name, score)


def _require_mapping(name: str, value: object, *, items: bool = False) -> None:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping")
    if items:
        for code in value:
            if not isinstance(code, str):
                raise ValueError(f"{name}[{code!r}] item code must be a string")


def _validated_rates(rates: Mapping[str, float]) -> dict:
    _require_mapping("rates", rates)
    if len(rates) < 2:
        raise ValueError(f"rates must hold at least two vendors, got {len(rates)}")
    return {v: _exact_input(f"rates[{v!r}]", r) for v, r in rates.items()}


def modified_z_scores(rates: Mapping[str, float]) -> dict:
    """Return the modified z-score of each vendor's unit rate for one item.

    M_i = 0.6745 (x_i - median) / MAD, where MAD is the median of
    |x_i - median|. When MAD is zero (more than half the rates are equal),
    a rate equal to the median scores 0 and any other rate scores ±inf.
    The median, MAD and score are computed exactly, so rates near the float
    limit do not overflow; a score beyond the float range is reported as ±inf.
    With two distinct rates the scores are always -0.6745 and +0.6745.

    Args:
        rates: Unit rate by vendor name, each in one currency per unit of
            quantity (for example USD per m); at least two vendors.

    Returns:
        Modified z-score by vendor name (dimensionless).

    Raises:
        ValueError: If fewer than two rates are given, a rate is not finite
            or beyond the float range, or a nonzero score is too small to be a
            nonzero float (about 4.9e-324; the message names the vendor).

    Reference: Iglewicz, B. and Hoaglin, D.C. (1993), How to Detect and
    Handle Outliers, ASQC Basic References in Quality Control, vol. 16.
    """
    return {v: _score_float(f"z-score of rates[{v!r}]", s)
            for v, s in _scores(_validated_rates(rates)).items()}


def reconcile_bid_tab(
    boq: Mapping[str, float],
    quotes: Mapping[str, Mapping[str, tuple]],
    z_limit: float = DEFAULT_Z_LIMIT,
    rel_tolerance: float = 0.005,
    abs_tolerance: float = 0.01,
) -> dict:
    """Reconcile vendor quotes against a bill of quantities.

    Args:
        boq: Quantity by item code, each non-negative, in the item's own unit
            of measure (for example m, t or count).
        quotes: For each vendor, a mapping of item code to
            ``(unit_rate, extended_amount)`` in one currency (for example USD).
        z_limit: Modified z-score above which a unit rate is an outlier
            (dimensionless, positive); 3.5 by default. A score exactly equal
            to the limit is not an outlier.
        rel_tolerance: Allowed extension error as a fraction of
            quantity × unit rate (dimensionless, non-negative).
        abs_tolerance: Allowed extension error in the quote currency (for
            example USD, non-negative); covers rounding to cents. An error
            exactly equal to max(abs_tolerance, rel_tolerance × |quantity ×
            unit rate|) is allowed.

    Returns:
        A dict with ``totals`` (sum of extended amounts by vendor, in the
        quote currency; amounts are floats, or exact ints for whole results
        with an integer or fraction input that a float would change),
        ``arithmetic`` (one entry per extension error),
        ``scope_gaps`` (``missing`` and ``extra`` item codes by vendor) and
        ``outliers`` (one entry per item and vendor with |z| > ``z_limit``,
        for every BOQ item priced by two or more vendors).

    Raises:
        ValueError: If a quantity, rate, amount or limit is missing, not a
            finite number, or out of range; or if an input, a vendor total, or
            the expected amount or difference of a reported extension error,
            is above the largest float or nonzero but too small to be a
            nonzero float (the message names it).

    Reference: arithmetic check and the modified z-score of Iglewicz and
    Hoaglin (1993); no cost-estimating standard is implemented here.
    """
    limit = _exact_input("z_limit", z_limit, _checks.require_positive)
    rel = _exact_input("rel_tolerance", rel_tolerance, _checks.require_non_negative)
    tol = _exact_input("abs_tolerance", abs_tolerance, _checks.require_non_negative)
    _require_mapping("boq", boq, items=True)
    _require_mapping("quotes", quotes)
    quantities = {i: _exact_input(f"boq[{i!r}]", q, _checks.require_non_negative)
                  for i, q in boq.items()}

    totals, arithmetic, scope_gaps = {}, [], {}
    rates_by_item: dict[str, dict[str, Fraction]] = {}
    rates_given: dict[str, dict[str, object]] = {}
    for vendor, lines in quotes.items():
        _require_mapping(f"quotes[{vendor!r}]", lines, items=True)
        total = Fraction(0)
        for item, line in lines.items():
            field = f"quotes[{vendor!r}][{item!r}]"
            if not isinstance(line, (tuple, list)) or len(line) != 2:
                raise ValueError(f"{field} must be (unit_rate, extended_amount), got {line!r}")
            rate = _exact_input(f"{field} unit_rate", line[0])
            quoted = line[1]  # reported as given; an integer is not rounded
            amount = _exact_input(f"{field} extended_amount", quoted)
            total += amount
            if item not in quantities:
                continue
            rates_by_item.setdefault(item, {})[vendor] = rate
            rates_given.setdefault(item, {})[vendor] = line[0]
            expected = quantities[item] * rate
            difference = amount - expected
            if abs(difference) > max(tol, rel * abs(expected)):
                arithmetic.append({
                    "vendor": vendor, "item": item, "quoted": quoted,
                    "expected": _report(f"{field} quantity × unit_rate", expected,
                                        boq[item], line[0]),
                    "difference": _report(f"{field} extension difference", difference,
                                          boq[item], line[0], quoted),
                })
        totals[vendor] = _report(f"totals[{vendor!r}]", total,
                                 *(line[1] for line in lines.values()))
        missing = sorted(set(quantities) - set(lines))
        extra = sorted(set(lines) - set(quantities))
        if missing or extra:
            scope_gaps[vendor] = {"missing": missing, "extra": extra}

    outliers = []
    for item, rates in rates_by_item.items():
        if len(rates) < 2:
            continue  # a single quote has no spread to compare against
        for vendor, score in _scores(rates).items():
            if abs(score) > limit:  # exact; a score equal to the limit passes
                outliers.append({"item": item, "vendor": vendor,
                                 "unit_rate": rates_given[item][vendor],
                                 "z_score": _score_float(
                                     f"z-score of {item!r} for {vendor!r}", score)})

    return {"totals": totals, "arithmetic": arithmetic,
            "scope_gaps": scope_gaps, "outliers": outliers}
