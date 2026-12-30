# ABOUTME: Life cycle costing calculations per BS15663 Part 2 (2001) and
# ABOUTME: marine transportation cost modelling per O&G Marine Transportations 0030-4.

import math
from collections.abc import Mapping, Set, Sized
from typing import Sequence

from assetutilities.calculations import _checks


def _check_rate(discount_rate: float) -> None:
    """Refuse a rate at which the factor 1 + r is zero, negative or undefined.

    A bool, None or string is refused by name first (#371).
    """
    _checks.require_finite("discount_rate", discount_rate)
    if not discount_rate > -1.0:
        raise ValueError(
            f"discount_rate must be a finite number above -1; got {discount_rate}"
        )


def _check_stream(name: str, values: Sequence[float]) -> None:
    """Require finite cash flows and non-negative physical output."""
    if not isinstance(values, Sized) or isinstance(
        values, (Mapping, Set, str, bytes, bytearray)
    ):
        raise ValueError(f"{name} must be an ordered sequence of numbers")
    if len(values) == 0:
        raise ValueError(f"{name} must hold at least one value")
    check = _checks.require_non_negative if name == "outputs" else _checks.require_finite
    for index, value in enumerate(values):
        check(f"{name}[{index}]", value)


def _discounted_sum(name: str, values: Sequence[float], r: float) -> float:
    """Return sum(v_t / (1 + r)**t), refusing a factor or total outside float range (#372).

    Near r = -1 the factor (1 + r)**t underflows to zero, and at a very large
    r it overflows; either would otherwise surface as ZeroDivisionError,
    OverflowError or a non-finite total.
    """
    terms = []
    for t, value in enumerate(values):
        try:
            factor = (1.0 + r) ** t
        except OverflowError:
            factor = math.inf
        if not (factor > 0.0 and math.isfinite(factor)):
            raise ValueError(
                f"discount_rate {r!r}: the discount factor (1 + r)**{t} is outside "
                "the floating-point range"
            )
        terms.append(value / factor)
    total = sum(terms)
    if not math.isfinite(total):
        raise ValueError(
            f"discount_rate {r!r}: the discounted {name} total is not a finite number"
        )
    return total


def net_present_value(costs: Sequence[float], discount_rate: float) -> float:
    """Return the Net Present Value of a cost stream.

    Each element of ``costs`` is the cost incurred at the start of that year,
    beginning at year 0 (i.e. the first element is undiscounted).

    NPV = sum(C_t / (1 + r)^t)  for t = 0, 1, ..., len(costs) - 1

    Args:
        costs: Sequence of costs by year (year-0 first), at least one, each in
            one currency (for example USD); the function is currency-agnostic.
        discount_rate: Annual discount rate as a decimal fraction per year
            (e.g. 0.08 for 8%), above -1.

    Returns:
        Net present value of the cost stream, in the currency of ``costs``
        (for example USD).

    Raises:
        ValueError: If costs is not a nonempty ordered sequence of finite numbers,
            discount_rate <= -1, or a discount factor or the total leaves
            the float range (#372).

    Reference: standard discounted cash flow, derived here as above. The
    module header names BS15663 Part 2 (2001), that is ISO 15663-2:2001, as
    the basis; its clause text has not been checked against a licensed copy.
    """
    _check_stream("costs", costs)
    _check_rate(discount_rate)
    return _discounted_sum("costs", costs, discount_rate)


def levelized_cost(
    costs: Sequence[float],
    outputs: Sequence[float],
    discount_rate: float,
) -> float:
    """Return the Levelized Cost of Energy / Output (LCOE).

    LCOE = sum(C_t / (1+r)^t) / sum(Q_t / (1+r)^t)

    Args:
        costs: Sequence of costs by year, each in one currency (for example
            USD).
        outputs: Sequence of non-negative output quantities by year (same length as costs),
            in any one unit of output (for example MW·h or bbl).
        discount_rate: Annual discount rate as a decimal fraction per year,
            above -1.

    Returns:
        Levelized cost per unit of output, in currency per unit of output
        (for example USD/bbl when costs are in USD and outputs in bbl).

    Raises:
        ValueError: If a stream is not a nonempty ordered sequence of finite numbers,
            the lengths differ, discount_rate <= -1, the discounted output is
            zero, or a discount factor or total leaves the float range (#372).

    Reference: standard discounted cash flow, derived here as above; the
    module header names ISO 15663-2:2001 (BS15663 Part 2), clause text not
    checked.
    """
    _check_stream("costs", costs)
    _check_stream("outputs", outputs)
    if len(outputs) != len(costs):
        raise ValueError(
            f"outputs must have the same length as costs; got {len(outputs)} "
            f"and {len(costs)}"
        )
    _check_rate(discount_rate)
    disc_costs = _discounted_sum("costs", costs, discount_rate)
    disc_output = _discounted_sum("outputs", outputs, discount_rate)
    if disc_output == 0.0:
        raise ValueError("outputs must not discount to a total of zero")
    return disc_costs / disc_output


def annual_equivalent_cost(npv: float, discount_rate: float, life_years: int) -> float:
    """Return the Annual Equivalent Cost (AEC).

    AEC = NPV * CRF, where CRF is the capital recovery factor.

    AEC = NPV * r / (1 - (1 + r)^(-n)), and NPV / n at r = 0 (its limit).

    Args:
        npv: Net present value of all life cycle costs, in one currency (for
            example USD).
        discount_rate: Annual discount rate as a decimal fraction per year,
            above -1.
        life_years: Asset service life in whole years, at least 1.

    Returns:
        Uniform annual cost equivalent to the given NPV over the asset life,
        in the currency of ``npv`` per year (for example USD/year): n equal
        payments at the end of years 1 to n.

    Raises:
        ValueError: If any argument is non-finite, discount_rate <= -1,
            life_years is not a positive whole number, or the result leaves
            the float range (#372).

    Reference: the capital recovery factor of standard discounted cash flow,
    derived here as above; the module header names ISO 15663-2:2001
    (BS15663 Part 2), clause text not checked.
    """
    npv = _checks.require_finite("npv", npv)
    _check_rate(discount_rate)
    life = _checks.require_finite("life_years", life_years)
    if life < 1 or not life.is_integer():
        raise ValueError(f"life_years must be a positive whole number; got {life_years}")
    r = float(discount_rate)
    n = int(life)
    if r == 0.0:
        return npv / n
    # expm1/log1p keep the factor accurate as r approaches zero.
    try:
        aec = npv * r / -math.expm1(-n * math.log1p(r))
    except OverflowError:
        aec = math.inf
    if not math.isfinite(aec):
        raise ValueError(
            f"discount_rate {r!r}: over {n} years the annual equivalent cost "
            "is outside the floating-point range"
        )
    return aec


def maintenance_cost_mtbf(
    cost_per_event: float,
    mtbf_years: float,
    years: float,
) -> float:
    """Return the expected total maintenance cost using MTBF-based modelling.

    expected_maintenance_cost = cost_per_event / MTBF * years

    Args:
        cost_per_event: Cost incurred each time a maintenance event occurs, in
            one currency (for example USD), zero or more.
        mtbf_years: Mean time between failures in years, positive.
        years: Period of interest in years, zero or more.

    Returns:
        Expected total maintenance cost over the specified period, in the
        currency of ``cost_per_event`` (for example USD). Undiscounted.

    Raises:
        ValueError: If an input is missing, NaN, infinite or outside the
            range above (issue #328); the message names the argument.

    Reference: derived here, expected events = years / MTBF (years / years),
    each at cost_per_event.
    """
    cost_per_event = _checks.require_non_negative("cost_per_event", cost_per_event)
    mtbf_years = _checks.require_positive("mtbf_years", mtbf_years)
    years = _checks.require_non_negative("years", years)
    return cost_per_event / mtbf_years * years


def marine_transport_cost(
    mobilization: float,
    transit_day_rate: float,
    transit_days: float,
    demobilization: float,
) -> float:
    """Return the total marine transportation cost.

    All charges, rates and durations must be finite and non-negative.
    total = mobilization + transit_day_rate * transit_days + demobilization

    Args:
        mobilization: One-off mobilization cost, in one currency (for example
            USD).
        transit_day_rate: Day rate while vessel is in transit, in that
            currency per day (for example USD/day).
        transit_days: Number of transit days (use effective_transit_days if
            weather downtime must be accounted for).
        demobilization: One-off demobilization cost, in the same currency
            (for example USD).

    Returns:
        Total marine transportation cost, in the same currency (for example
        USD).

    Reference: derived here, a sum of the cost items above (USD/day * days =
    USD). The module header names an internal marine transportation
    document, which is not public and was not opened here.
    """
    mobilization = _checks.require_non_negative("mobilization", mobilization)
    transit_day_rate = _checks.require_non_negative("transit_day_rate", transit_day_rate)
    transit_days = _checks.require_non_negative("transit_days", transit_days)
    demobilization = _checks.require_non_negative("demobilization", demobilization)
    return mobilization + transit_day_rate * transit_days + demobilization


def effective_transit_days(nominal_days: float, downtime_fraction: float) -> float:
    """Return the weather-adjusted effective number of transit days.

    effective_transit_days = nominal_days / (1 - downtime_fraction)

    A downtime_fraction of 0.20 means 20 % of calendar time is lost to weather,
    so the vessel needs 25 % more calendar days to complete the transit.

    Args:
        nominal_days: Planned transit duration in days under ideal conditions,
            zero or more.
        downtime_fraction: Fraction of time lost to weather (0 <= fraction < 1).

    Returns:
        Effective transit days after accounting for weather downtime.

    Raises:
        ValueError: If downtime_fraction is outside [0, 1) or nominal_days is
            negative, or either is NaN, infinite or missing (issue #328); the
            message names the argument.

    Reference: derived here: working days are (1 - downtime_fraction) of
    calendar days, so calendar days = nominal days / (1 - fraction).
    """
    _checks.require_non_negative("nominal_days", nominal_days)
    _checks.require_in_range(
        "downtime_fraction", downtime_fraction, 0.0, 1.0, high_inclusive=False
    )
    return nominal_days / (1.0 - downtime_fraction)


def total_installed_cost(
    equipment: float,
    transport: float,
    installation: float,
    commissioning: float,
    contingency: float,
) -> float:
    """Return the Total Installed Cost (TIC) of an asset.

    All budget items must be finite and non-negative.
    TIC = equipment + transport + installation + commissioning + contingency

    Args:
        equipment: Procurement cost of the equipment, in one currency (for
            example USD).
        transport: Marine / land transportation cost to site, same currency
            (USD in the example).
        installation: Offshore / onsite installation cost, same currency
            (USD in the example).
        commissioning: Pre-operational testing and commissioning cost, same
            currency (USD in the example).
        contingency: Risk-based contingency allowance, as an amount in the
            same currency (USD in the example), not a percentage.

    Returns:
        Total installed cost, in the same currency (for example USD).

    Reference: derived here, the sum of the five cost items.
    """
    equipment = _checks.require_non_negative("equipment", equipment)
    transport = _checks.require_non_negative("transport", transport)
    installation = _checks.require_non_negative("installation", installation)
    commissioning = _checks.require_non_negative("commissioning", commissioning)
    contingency = _checks.require_non_negative("contingency", contingency)
    return equipment + transport + installation + commissioning + contingency
