# ABOUTME: One S-N curve helper: cycles to failure on a one- or two-slope curve.
# ABOUTME: Holds the DNV-RP-C203 (October 2011) D-curve rows used by riser_viv.
"""Cycles to failure on a one- or two-slope S-N curve.

Curve form, DNV-RP-C203 (October 2011) section 2.4.4, equation (2.4.1)::

    N = a1 / S**m1                 while a1 / S**m1 <= knee_cycles
    N = a2 / S**m2                 beyond the knee (two-slope curves only)

S is the stress range and a1, a2 are the intercepts in the stress unit of S
raised to the slope (for DNV-RP-C203, MPa**m cycles). A one-slope curve has no
knee and uses a1 and m1 at every cycle count.

The nominal switch uses the cycle count from the first segment, as in
DNV-RP-C203: the knee is at 1e7 cycles in air (Table 2-1) and at 1e6 cycles in
seawater with cathodic protection (Table 2-2). The thickness correction and the
low-cycle cap at the B1 curve below 1e5 cycles are not applied.

The tabulated log intercepts have finite precision. At the nominal switch
the two equations can give different lives. This implementation uses a
conservative envelope at the join (see sn_cycles_to_failure). This numerical
safeguard is separate from the reference equations.

The D-curve rows below agree with digitalmodel ``fatigue/c203_sn_tables.py``
(class D of ``BILINEAR``, verified there against the 2011 edition).
"""
from __future__ import annotations

import math
import sys
from collections.abc import Mapping
from typing import NamedTuple

from assetutilities.calculations._checks import require_positive


class SNCurve(NamedTuple):
    """A one- or two-slope S-N curve.

    Attributes:
        a1_stress_unit_pow_m1_cycles: Intercept of the first segment, in
            (stress unit)**m1 cycles. Must be positive.
        m1: Slope of the first segment (dimensionless), positive.
        a2_stress_unit_pow_m2_cycles: Intercept of the second segment, in
            (stress unit)**m2 cycles; None for a one-slope curve.
        m2: Slope of the second segment; None for a one-slope curve.
        knee_cycles: Cycle count at the slope change; None for a one-slope
            curve.
        reference: Publication, edition and table the constants come from.
    """

    a1_stress_unit_pow_m1_cycles: float
    m1: float
    a2_stress_unit_pow_m2_cycles: float | None = None
    m2: float | None = None
    knee_cycles: float | None = None
    reference: str = "caller-supplied constants"


#: DNV-RP-C203 (October 2011), detail category D, S in MPa.
#: "air": Table 2-1, m1 = 3, log a1 = 12.164, m2 = 5, log a2 = 15.606, knee 1e7.
#: "seawater_cp": Table 2-2, m1 = 3, log a1 = 11.764, m2 = 5, log a2 = 15.606,
#: knee 1e6. Fatigue limit at 1e7 cycles 52.63 MPa in both.
DNV_RP_C203_2011_D_LOG10: Mapping[str, Mapping[str, float]] = {
    "air": {"m1": 3.0, "log_a1": 12.164, "m2": 5.0, "log_a2": 15.606,
            "knee_cycles": 1e7},
    "seawater_cp": {"m1": 3.0, "log_a1": 11.764, "m2": 5.0, "log_a2": 15.606,
                    "knee_cycles": 1e6},
}


def dnv_rp_c203_2011_d_curve(environment: str) -> SNCurve:
    """The DNV-RP-C203 (October 2011) D-curve for ``"air"`` or ``"seawater_cp"``.

    Raises:
        ValueError: If ``environment`` is not one of the two tabulated rows.
    """
    if environment not in DNV_RP_C203_2011_D_LOG10:
        raise ValueError(
            f"environment must be one of {sorted(DNV_RP_C203_2011_D_LOG10)}, "
            f"got {environment!r}"
        )
    row = DNV_RP_C203_2011_D_LOG10[environment]
    table = "Table 2-1" if environment == "air" else "Table 2-2"
    return SNCurve(
        a1_stress_unit_pow_m1_cycles=10.0 ** row["log_a1"],
        m1=row["m1"],
        a2_stress_unit_pow_m2_cycles=10.0 ** row["log_a2"],
        m2=row["m2"],
        knee_cycles=row["knee_cycles"],
        reference=f"DNV-RP-C203 (October 2011) {table}, D-curve, S in MPa",
    )


def _check_curve(curve: SNCurve) -> SNCurve:
    """Return ``curve`` with its constants as floats, or raise naming the field.

    Uses the shared checks, so None, booleans and strings are refused and
    any real number type (NumPy scalars included) is accepted (#375).
    """
    a1 = require_positive("a1_stress_unit_pow_m1_cycles", curve.a1_stress_unit_pow_m1_cycles)
    m1 = require_positive("m1", curve.m1)
    second = (curve.a2_stress_unit_pow_m2_cycles, curve.m2, curve.knee_cycles)
    if all(v is None for v in second):
        return curve._replace(a1_stress_unit_pow_m1_cycles=a1, m1=m1)
    if any(v is None for v in second):
        raise ValueError(
            "a two-slope curve needs a2_stress_unit_pow_m2_cycles, m2 and "
            "knee_cycles; a one-slope curve gives none of them"
        )
    return curve._replace(
        a1_stress_unit_pow_m1_cycles=a1,
        m1=m1,
        a2_stress_unit_pow_m2_cycles=require_positive(
            "a2_stress_unit_pow_m2_cycles", curve.a2_stress_unit_pow_m2_cycles
        ),
        m2=require_positive("m2", curve.m2),
        knee_cycles=require_positive("knee_cycles", curve.knee_cycles),
    )


def _exp_or_inf(exponent: float) -> float:
    """e**exponent, or infinity when it is beyond the largest double."""
    try:
        return math.exp(exponent)
    except OverflowError:
        return math.inf


def _cycles(intercept: float, stress: float, slope: float) -> float:
    """intercept / stress**slope, in log space when the power underflows (#401)."""
    power = stress**slope
    if power >= sys.float_info.min:
        return intercept / power
    # Zero, or subnormal and so short of digits.
    return _exp_or_inf(math.log(intercept) - slope * math.log(stress))


def sn_cycles_to_failure(stress_range: float, curve: SNCurve) -> float:
    """Cycles to failure N for a stress range on a one- or two-slope curve.

    Args:
        stress_range: Stress range S, positive, in the stress unit of the
            curve intercepts (MPa for the DNV-RP-C203 rows).
        curve: The S-N curve.

    Returns:
        Cycles to failure N (cycles). A one-slope curve gives a1 / S**m1;
        a two-slope curve switches at the stress where N1 = knee_cycles.
        The shorter life governs at the join. If N2 is shorter there, cap
        N1 at that life until it falls below the cap. If N2 is longer,
        lower its intercept to meet N1 at the join. Neither adjustment
        increases predicted life. A life beyond the largest double
        (about 1.8e308) is returned as infinity.

    Raises:
        ValueError: If the stress range or a curve constant is missing, a
            boolean, not a number, or not positive and finite, or a two-slope
            curve lacks one of a2, m2 and knee_cycles.
    """
    stress_range = require_positive("stress_range", stress_range)
    curve = _check_curve(curve)
    a1, m1 = curve.a1_stress_unit_pow_m1_cycles, curve.m1
    knee = curve.knee_cycles
    if knee is None:
        return float(_cycles(a1, stress_range, m1))

    # Use the first segment to locate the switch, with no rounding of
    # stress or cycle count. Both branches must approach the shorter life.
    s_knee = (a1 / knee) ** (1 / m1)
    a2, m2 = curve.a2_stress_unit_pow_m2_cycles, curve.m2
    if stress_range >= s_knee:
        return float(min(_cycles(a1, stress_range, m1), _cycles(a2, s_knee, m2)))
    power = stress_range**m2
    if power >= sys.float_info.min:
        return float(min(a2, knee * s_knee**m2) / power)
    # The power underflows (#401): take the shorter life in log space.
    log_s = math.log(stress_range)
    log_n = min(math.log(a2) - m2 * log_s, math.log(knee) + m2 * (math.log(s_knee) - log_s))
    return _exp_or_inf(log_n)
