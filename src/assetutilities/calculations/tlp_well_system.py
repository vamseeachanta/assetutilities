# ABOUTME: TLP well system and riser engineering calculations.
# ABOUTME: Implements Javanmardi 1995, Fox 1995, Larimore 1998, Carminati 1999, Barton 1999.

"""TLP (Tension Leg Platform) well system and riser calculations.

References:
- Javanmardi, K. et al. (1995) — Auger TLP Well System Challenges, OTC.
- Fox, S.A. et al. (1995) — Design Analysis and Full Scale Pro, OTC.
- Larimore, D. et al. (1998) — Case History: First Diverless, OTC.
- Carminati, J.R. et al. (1999) — Ursa TLP Well System, OTC.
- Barton, D.R. et al. (1999) — Genesis Project Development Wells, OTC.
"""

import math
from typing import List, Tuple

from assetutilities.calculations import _checks
from assetutilities.calculations._precision import at_limit, damage_sum, decimal_fraction
from assetutilities.calculations.sn_curve import SNCurve, sn_cycles_to_failure


def tendon_effective_tension(
    t_pretension: float,
    delta_t_hull: float,
) -> float:
    """Compute effective TLP tendon tension after hull motion load change.

    T_eff = T_pretension - delta_T_hull_motion

    Args:
        t_pretension: Tendon pre-tension [N].
        delta_t_hull: Tension reduction due to hull motion [N].

    Returns:
        Effective tendon tension [N].

    Raises:
        ValueError: If the resulting effective tension would be non-positive.

    Reference: derived here, an axial force balance T_eff = T_pretension -
    delta_T_hull (N - N = N). The module header lists the TLP papers this
    module was written from; none is traced to this line.
    """
    _checks.require_positive("t_pretension", t_pretension)
    _checks.require_finite("delta_t_hull", delta_t_hull)
    t_eff = t_pretension - delta_t_hull
    if t_eff <= 0.0:
        raise ValueError(
            f"effective tension must be positive; got {t_eff:.3e} N. "
            "Check pretension and hull motion parameters."
        )
    return float(t_eff)


def riser_tensioner_stroke(
    length: float,
    delta_vert: float,
    delta_horiz: float,
) -> float:
    """Compute tensioner stroke required to accommodate riser displacement.

    s = sqrt((L + delta_vert)^2 + delta_horiz^2) - L

    The stroke accounts for both vertical (heave) and horizontal (offset)
    platform displacement components.

    Args:
        length: Nominal riser length from tensioner to wellhead [m].
        delta_vert: Vertical displacement (positive downward) [m].
        delta_horiz: Horizontal offset [m].

    Returns:
        Required tensioner stroke [m].

    Raises:
        ValueError: If length is non-positive.

    Reference: derived here from the geometry: the distance from the
    wellhead to the displaced tensioner, sqrt((L + dv)^2 + dh^2), minus the
    nominal length L, all in m.
    """
    _checks.require_positive("length", length)
    _checks.require_finite("delta_vert", delta_vert)
    _checks.require_finite("delta_horiz", delta_horiz)
    # Rationalise the difference so a small extension survives subtraction.
    displaced = math.hypot(length + delta_vert, delta_horiz)
    return (delta_vert * (2 * length + delta_vert) + delta_horiz**2) / (displaced + length)


def wellhead_fatigue_accumulation(
    stress_ranges: List[float],
    annual_cycles: List[float],
    service_years: float,
    a_param: float,
    m_param: float,
) -> float:
    """Accumulate wellhead fatigue damage over a service life using Miner's rule.

    D = sum(n_i / N_fi)  where  N_fi = A / (Delta_sigma_i)^m

    Each stress range bin contributes n_total = annual_cycles * service_years
    applied cycles against the S-N endurance N_fi.

    Args:
        stress_ranges: List of stress ranges for each bin [Pa or consistent units].
        annual_cycles: Annual cycle count for each stress range bin
            [cycles/year], zero or more.
        service_years: Total service life [years], zero or more.
        a_param: S-N curve intercept constant A (cycles at unit stress range).
        m_param: S-N curve slope exponent m.

    Returns:
        Total accumulated fatigue damage (dimensionless Miner's sum).

    Raises:
        ValueError: If stress_ranges and annual_cycles have different lengths,
            a stress range is not positive, or A or m is not positive
            (checked by :func:`assetutilities.calculations.sn_curve.sn_cycles_to_failure`).
            A negative, NaN, infinite or missing annual cycle count or
            service_years raises ValueError naming it (issue #320).

    Reference: derived here, the linear Palmgren-Miner sum with n_i = annual
    cycles * years and N_fi from the one-slope S-N curve of
    :mod:`assetutilities.calculations.sn_curve`. The intercept A is in the
    stress unit of ``stress_ranges`` raised to m, times cycles.
    """
    _checks.require_positive("a_param", a_param)
    _checks.require_positive("m_param", m_param)
    if len(stress_ranges) != len(annual_cycles):
        raise ValueError(
            "stress_ranges and annual_cycles must have the same length; "
            f"got {len(stress_ranges)} and {len(annual_cycles)}"
        )
    _checks.require_non_negative("service_years", service_years)
    for i, n_annual in enumerate(annual_cycles):
        _checks.require_non_negative(f"annual_cycles[{i}]", n_annual)
    fractions = []
    for i, (sigma, n_annual) in enumerate(zip(stress_ranges, annual_cycles)):
        _checks.require_positive(f"stress_ranges[{i}]", sigma)
        n_total = n_annual * service_years
        n_f = sn_cycles_to_failure(sigma, SNCurve(a_param, m_param))
        fractions.append(n_total / n_f)
    return damage_sum(fractions)


def riser_interference_check(
    tensioned_riser_od: float,
    drilling_riser_od: float,
    centre_to_centre: float,
    min_gap: float = 0.0,
) -> Tuple[bool, float]:
    """Check whether tensioned and drilling risers maintain adequate separation.

    Computes the clear gap between riser outer surfaces:
        gap = centre_to_centre - (tensioned_riser_od / 2) - (drilling_riser_od / 2)

    Args:
        tensioned_riser_od: Outer diameter of the tensioned production riser [m].
        drilling_riser_od: Outer diameter of the drilling riser [m].
        centre_to_centre: Centre-to-centre distance between risers [m].
        min_gap: Minimum acceptable clear gap [m]. Defaults to 0.0 (no contact).

    Returns:
        Tuple of (is_clear: bool, minimum_separation: float [m]).
        is_clear is True when gap > min_gap.

    Raises:
        ValueError: If either diameter is non-positive, the distance or gap
            requirement is negative, or any input is non-finite.

    Reference: derived here from the geometry of two parallel circles: the
    clear gap is the centre distance minus both radii, in m.
    """
    _checks.require_non_negative("centre_to_centre", centre_to_centre)
    _checks.require_non_negative("min_gap", min_gap)
    if not (math.isfinite(tensioned_riser_od) and tensioned_riser_od > 0
            and math.isfinite(drilling_riser_od) and drilling_riser_od > 0):
        raise ValueError(
            "outer diameter must be positive and finite, "
            f"got tensioned_riser_od={tensioned_riser_od}, "
            f"drilling_riser_od={drilling_riser_od}"
        )
    # Compare the supplied decimals exactly. Subtracting two binary radii
    # in sequence can turn contact into clearance or depend on riser order.
    d1, d2, spacing, required = (
        decimal_fraction(x) for x in (tensioned_riser_od, drilling_riser_od, centre_to_centre, min_gap)
    )
    separation = spacing - (d1 + d2) / 2
    return separation > required, at_limit(separation, min_gap)


def critical_damping_ratio(
    C: float,
    K: float,
    M: float,
) -> float:
    """Compute the critical damping ratio for a TLP hull or riser system.

    zeta = C / (2 * sqrt(K * M))

    Args:
        C: Damping coefficient [N·s/m].
        K: Stiffness [N/m].
        M: Mass (including added mass) [kg].

    Returns:
        Critical damping ratio zeta (dimensionless).

    Raises:
        ValueError: If K or M are non-positive.

    Reference: derived here, the damping ratio of a linear single-degree-of-
    freedom oscillator, zeta = C / C_cr with C_cr = 2 * sqrt(K * M);
    (N·s/m) / sqrt(N/m * kg) is dimensionless.
    """
    _checks.require_positive("K", K)
    _checks.require_positive("M", M)
    _checks.require_non_negative("C", C)
    zeta = C / (2.0 * math.sqrt(K * M))
    return float(zeta)


def platform_set_down(
    length: float,
    delta_horiz: float,
) -> float:
    """Compute TLP platform vertical set-down due to horizontal offset.

    For a TLP tendon of length L displaced horizontally by delta_horiz,
    the platform descends by:
        theta = arcsin(delta_horiz / L)
        delta_z = L * (1 - cos(theta))

    This is geometrically equivalent to delta_z = L - sqrt(L^2 - delta_horiz^2).

    Args:
        length: Tendon length (water depth) [m].
        delta_horiz: Horizontal offset of the platform [m].

    Returns:
        Vertical set-down delta_z [m] (positive downward).

    Raises:
        ValueError: If length is non-positive or abs(delta_horiz) >= length.

    Reference: derived here from the geometry of a rigid tendon of length L
    pivoting about its anchor: delta_z = L * (1 - cos(arcsin(dh / L))), in m.
    """
    _checks.require_positive("length", length)
    _checks.require_finite("delta_horiz", delta_horiz)
    if abs(delta_horiz) >= length:
        raise ValueError(
            f"magnitude of delta_horiz must be less than length, "
            f"got delta_horiz={delta_horiz}, length={length}"
        )
    # L - sqrt(L² - x²) = x² / (L + sqrt(L² - x²)).
    vertical = math.sqrt((length - delta_horiz) * (length + delta_horiz))
    return delta_horiz**2 / (length + vertical)
