"""Preserve the side of a limit through arithmetic and float output (#341)."""

import math
from fractions import Fraction
from functools import lru_cache, wraps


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
    if total in (math.nextafter(1.0, 0.0), 1.0):
        exact = sum(map(decimal_fraction, fractions))
        if exact >= 1:
            return at_limit(exact)
    return total


@lru_cache(maxsize=1)
def guard_pressure_boundary(screen, public_module):
    """Decide the sign of the radicand from the decimal inputs (#325).

    The paired engine subtracts and multiplies in binary floating point, so
    a compression just above the reference force can round below it and
    return a small positive frequency, and one just below can round above
    it and be refused. The engine still validates every input first.
    """

    @wraps(screen)
    def checked(
        fn_vacuum_hz,
        internal_pressure_psi,
        external_pressure_psi,
        pipe_cross_section_in2,
        riser_length_ft,
        riser_weight_lbf,
    ):
        try:
            frequency = screen(
                fn_vacuum_hz,
                internal_pressure_psi,
                external_pressure_psi,
                pipe_cross_section_in2,
                riser_length_ft,
                riser_weight_lbf,
            )
        except ValueError as error:
            # Input validation errors stand. Only the engine's negative
            # radicand refusal is rechecked below.
            if "buckled" not in str(error):
                raise
            frequency = None

        # Keep the engine's W/pi² reference force. Compare the input
        # decimals before subtraction or multiplication can round to it.
        reference = decimal_fraction(riser_weight_lbf / math.pi**2)
        compression = (
            decimal_fraction(internal_pressure_psi)
            - decimal_fraction(external_pressure_psi)
        ) * decimal_fraction(pipe_cross_section_in2)
        if compression > reference:
            raise ValueError(
                "internal_pressure_psi gives a negative radicand. The legacy "
                "screen indicates a buckled riser (assetutilities #325)"
            )
        if compression == reference:
            # Exact decimal cancellation leaves a zero radicand, whatever
            # the binary engine returned (e.g. 1.4 - 0.9 psi over 2 in²).
            return 0.0
        if frequency:
            return frequency
        return fn_vacuum_hz * math.sqrt((reference - compression) / reference)

    # Pickle must look up the guarded function at its public import path.
    checked.__module__ = public_module
    checked.__doc__ = (
        "Legacy screen (#325). The Kim attribution is unverified. The sign "
        "of the radicand is checked against the decimal pressure and area "
        "inputs using the original reference force in lbf.\n\n" + (screen.__doc__ or "")
    )
    return checked
