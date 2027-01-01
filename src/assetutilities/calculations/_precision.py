"""Preserve the side of a limit through arithmetic and float output (#341)."""

import math
from fractions import Fraction
from functools import lru_cache, wraps

from . import _checks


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


def damage_sum(
    blocks: list[tuple[float, float]], service_years: float = 1.0
) -> float:
    """Sum Palmgren-Miner cycle ratios exactly before rounding at failure."""
    # A rounded quotient can lose the distinction between D < 1 and D = 1.
    total = sum(
        decimal_fraction(cycles) / decimal_fraction(life)
        for cycles, life in blocks
    )
    return at_limit(total * decimal_fraction(service_years))


@lru_cache(maxsize=1)
def guard_pressure_boundary(screen, public_module):
    """Decide the sign of the radicand from the decimal inputs (#325).

    The paired engine subtracts and multiplies in binary floating point, so
    a compression just above the reference force can round below it and
    return a small positive frequency, and one just below can round above
    it and be refused. Validate each scalar before calling the legacy engine.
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
        # The legacy engine can accept NumPy durations as numbers and multiply
        # in fixed-width integer arithmetic. Pass checked floats to the engine,
        # retaining the original pressures and area for the decimal comparison.
        vacuum = _checks.require_positive("fn_vacuum_hz", fn_vacuum_hz)
        internal = _checks.require_non_negative("internal_pressure_psi", internal_pressure_psi)
        external = _checks.require_non_negative("external_pressure_psi", external_pressure_psi)
        area = _checks.require_non_negative("pipe_cross_section_in2", pipe_cross_section_in2)
        length = _checks.require_positive("riser_length_ft", riser_length_ft)
        weight = _checks.require_positive("riser_weight_lbf", riser_weight_lbf)
        try:
            frequency = screen(vacuum, internal, external, area, length, weight)
        except ValueError as error:
            # Input validation errors stand. Only the engine's negative
            # radicand refusal is rechecked below.
            if "buckled" not in str(error):
                raise
            frequency = None

        # Keep the engine's W/pi² reference force. Compare the input
        # decimals before subtraction or multiplication can round to it.
        reference = decimal_fraction(weight / math.pi**2)
        compression = (
            decimal_fraction(internal_pressure_psi)
            - decimal_fraction(external_pressure_psi)
        ) * decimal_fraction(pipe_cross_section_in2)
        if compression > reference:
            raise ValueError(
                "internal_pressure_psi gives a negative radicand. The legacy "
                "model gives no real frequency with the assumed W/pi² reference force "
                "(assetutilities #325)"
            )
        if compression == reference:
            # Exact decimal cancellation leaves a zero radicand, whatever
            # the binary engine returned (e.g. 1.4 - 0.9 psi over 2 in²).
            return 0.0
        if frequency:
            return frequency
        return vacuum * math.sqrt((reference - compression) / reference)

    # Pickle must look up the guarded function at its public import path.
    checked.__module__ = public_module
    # The pinned engine's docstring draws a physical conclusion from the sign.
    checked.__doc__ = """Return the legacy pressure-adjusted frequency in Hz (#325).

    The assumed reference force is W/pi² in lbf. Its attribution to Kim
    (1975) is unverified. The model multiplies the vacuum frequency by
    sqrt(1 + (external pressure - internal pressure) * area / reference force).

    All inputs must be finite real scalars. Booleans, masked values, dates
    and durations are refused. The decimal pressure and area inputs determine
    the sign of the radicand.

    Args:
        fn_vacuum_hz: Positive vacuum frequency in Hz.
        internal_pressure_psi: Non-negative bore pressure in psi.
        external_pressure_psi: Non-negative external pressure in psi.
        pipe_cross_section_in2: Non-negative bore area in square inches.
        riser_length_ft: Positive suspended length in ft, checked but unused.
        riser_weight_lbf: Positive total weight W in lbf.

    Returns:
        Adjusted frequency in Hz, zero at exact cancellation.

    Raises:
        ValueError: Invalid input or a negative radicand. With a negative
            radicand the model gives no real frequency.
    """
    return checked
