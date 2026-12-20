"""Preserve the side of a limit through arithmetic and float output (#341)."""

import math
from fractions import Fraction


def decimal_fraction(value: float) -> Fraction:
    """Use the round-trip decimal input, e.g. 0.1 as 1/10, without a tolerance."""
    return Fraction(str(value))


def at_limit(value: Fraction, limit: float = 1.0, *other_limits: float) -> float:
    """Keep an unequal result distinguishable if it would display as the limit.

    Use the nearest float on the correct side only when the ordinary float
    conversion would erase the difference. Exact equality stays equality.
    """
    result = float(value)
    if result in (limit, *other_limits):
        threshold = decimal_fraction(result)
        if value != threshold:
            return math.nextafter(result, math.inf if value > threshold else -math.inf)
    return result


def damage_sum(fractions: list[float]) -> float:
    """Accumulate Miner fractions independent of bin order.

    Retain an excess smaller than half a float step above unity. Do not
    downgrade a failure at unity based on already divided fractions.
    """
    total = math.fsum(fractions)
    if total == 1.0 and sum(map(decimal_fraction, fractions)) > 1:
        return math.nextafter(1.0, math.inf)
    return total
