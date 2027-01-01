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
import warnings
from functools import lru_cache, wraps
from typing import List

from assetutilities.calculations import _checks
from assetutilities.calculations._precision import damage_sum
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
    blocks = []
    for i, (sigma, n_annual) in enumerate(zip(stress_ranges, annual_cycles)):
        _checks.require_positive(f"stress_ranges[{i}]", sigma)
        n_f = sn_cycles_to_failure(sigma, SNCurve(a_param, m_param))
        if n_f != math.inf:  # An infinite S-N life contributes zero damage.
            blocks.append((n_annual, n_f))
    return damage_sum(blocks, service_years)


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


_MOVED = ("riser_tensioner_stroke", "riser_interference_check", "critical_damping_ratio")
__all__ = ["tendon_effective_tension", "wellhead_fatigue_accumulation", "platform_set_down", *_MOVED]


def __dir__():
    return sorted(set(globals()).union(_MOVED))


@lru_cache(maxsize=1)
def _positive_down_stroke(stroke):
    # The migrated engine adds heave to the separation. Avoid reversing
    # the sign twice if the installed engine already subtracts it.
    if stroke(2.0, 1.0, 0.0) == -1.0:
        return stroke

    @wraps(stroke, assigned=("__name__", "__qualname__", "__annotations__"))
    def signed(length, delta_vert, delta_horiz):
        """Compute the change in distance to a fixed wellhead below the tensioner.

        Args:
            length: Initial vertical separation [m], positive.
            delta_vert: Platform displacement [m], positive downward.
            delta_horiz: Horizontal offset [m].

        Returns:
            Signed stroke [m], positive for extension and negative for shortening.

        Reference: Pythagoras. Downward motion reduces the vertical separation,
        so the stroke is hypot(length - delta_vert, delta_horiz) - length.
        """
        down = _checks.require_finite("delta_vert", delta_vert)
        return stroke(length, -down, delta_horiz)

    return signed


def __getattr__(name: str):
    if name not in _MOVED:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from ._moved import resolve

    target = "digitalmodel.subsea.riser.tlp"

    warnings.warn(
        f"{__name__}.{name} moved to {target}.{name}",
        DeprecationWarning,
        stacklevel=2,
    )
    function = resolve(target, name)
    if name == "riser_tensioner_stroke":
        return _positive_down_stroke(function)
    return function
