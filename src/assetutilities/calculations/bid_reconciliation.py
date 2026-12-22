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
"""
from __future__ import annotations

import math
import statistics
from typing import Mapping

from assetutilities.calculations import _checks

# Iglewicz and Hoaglin (1993): 0.6745 is the 0.75 quantile of the standard
# normal distribution; |M| > 3.5 is their suggested outlier limit.
_MAD_SCALE = 0.6745
DEFAULT_Z_LIMIT = 3.5


def modified_z_scores(rates: Mapping[str, float]) -> dict:
    """Return the modified z-score of each vendor's unit rate for one item.

    M_i = 0.6745 (x_i - median) / MAD, where MAD is the median of
    |x_i - median|. When MAD is zero (at least half the rates are equal),
    a rate equal to the median scores 0 and any other rate scores ±inf.

    Args:
        rates: Unit rate by vendor name, each in one currency per unit of
            quantity (for example USD per m); at least two vendors.

    Returns:
        Modified z-score by vendor name (dimensionless).

    Raises:
        ValueError: If fewer than two rates are given or a rate is not finite.

    Reference: Iglewicz, B. and Hoaglin, D.C. (1993), How to Detect and
    Handle Outliers, ASQC Basic References in Quality Control, vol. 16.
    """
    if len(rates) < 2:
        raise ValueError(f"rates must hold at least two vendors, got {len(rates)}")
    values = {v: _checks.require_finite(f"rates[{v!r}]", r) for v, r in rates.items()}
    median = statistics.median(values.values())
    mad = statistics.median(abs(x - median) for x in values.values())
    if mad == 0.0:
        return {v: 0.0 if x == median else math.copysign(math.inf, x - median)
                for v, x in values.items()}
    return {v: _MAD_SCALE * (x - median) / mad for v, x in values.items()}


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
            (dimensionless, positive); 3.5 by default.
        rel_tolerance: Allowed extension error as a fraction of
            quantity × unit rate (dimensionless, non-negative).
        abs_tolerance: Allowed extension error in the quote currency (for
            example USD, non-negative); covers rounding to cents.

    Returns:
        A dict with ``totals`` (sum of extended amounts by vendor, in the
        quote currency), ``arithmetic`` (one entry per extension error),
        ``scope_gaps`` (``missing`` and ``extra`` item codes by vendor) and
        ``outliers`` (one entry per item and vendor with |z| > ``z_limit``).

    Raises:
        ValueError: If a quantity, rate, amount or limit is missing, not a
            finite number, or out of range.

    Reference: arithmetic check and the modified z-score of Iglewicz and
    Hoaglin (1993); no cost-estimating standard is implemented here.
    """
    _checks.require_positive("z_limit", z_limit)
    _checks.require_non_negative("rel_tolerance", rel_tolerance)
    _checks.require_non_negative("abs_tolerance", abs_tolerance)
    quantities = {i: _checks.require_non_negative(f"boq[{i!r}]", q) for i, q in boq.items()}

    totals, arithmetic, scope_gaps = {}, [], {}
    rates_by_item: dict[str, dict[str, float]] = {}
    for vendor, lines in quotes.items():
        total = 0.0
        for item, line in lines.items():
            if not isinstance(line, (tuple, list)) or len(line) != 2:
                raise ValueError(
                    f"quotes[{vendor!r}][{item!r}] must be (unit_rate, extended_amount), got {line!r}"
                )
            rate = _checks.require_finite(f"quotes[{vendor!r}][{item!r}] unit_rate", line[0])
            amount = _checks.require_finite(f"quotes[{vendor!r}][{item!r}] extended_amount", line[1])
            total += amount
            if item not in quantities:
                continue
            rates_by_item.setdefault(item, {})[vendor] = rate
            expected = quantities[item] * rate
            if abs(amount - expected) > max(abs_tolerance, rel_tolerance * abs(expected)):
                arithmetic.append({"vendor": vendor, "item": item, "quoted": amount,
                                   "expected": expected, "difference": amount - expected})
        totals[vendor] = total
        missing = sorted(set(quantities) - set(lines))
        extra = sorted(set(lines) - set(quantities))
        if missing or extra:
            scope_gaps[vendor] = {"missing": missing, "extra": extra}

    outliers = []
    for item, rates in rates_by_item.items():
        if len(rates) < 3:
            continue  # a median of two cannot single either out
        for vendor, z in modified_z_scores(rates).items():
            if abs(z) > z_limit:
                outliers.append({"item": item, "vendor": vendor,
                                 "unit_rate": rates[vendor], "z_score": z})

    return {"totals": totals, "arithmetic": arithmetic,
            "scope_gaps": scope_gaps, "outliers": outliers}
