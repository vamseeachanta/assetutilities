# ABOUTME: Wellhead and conductor fatigue calculations from OTC deepwater drilling literature.
# ABOUTME: Implements Chen 1989 S-N fatigue, Sweeney 1991 HPHT effective stress, Allen 1998 VIV, Denison 1997 Mars TLP, Britton 1987.

"""
Wellhead and Conductor Fatigue Calculations
============================================
References:
  - Chen, W.C. 1989 - Fatigue Life Predictions for Threaded TLP (OTC)
  - Sweeney, T., et al, 1991 - Behaviour of 15ksi Subsea Wellhead (OTC)
  - Allen, D.W., 1998 - Vortex-Induced Vibration of Deepwater Risers (OTC)
  - Denison, E.B., et al, 1997 - Mars TLP Drilling and Production (OTC)
  - Britton, J.S., et al, 1987 - Improving Wellhead Performance (OTC)

All stress values in psi, forces in lbf, stiffness in consistent units.
"""

import math

from assetutilities.calculations import _checks
from assetutilities.calculations._precision import damage_sum
from assetutilities.calculations import sn_curve as _sn_curve

# Seconds in a year (365.25 days)
_SECONDS_PER_YEAR: float = 365.25 * 24.0 * 3600.0


def sn_cycles_to_failure(
    delta_sigma: float,
    A: float,
    m: float,
) -> float:
    """Compute cycles to failure using the S-N (Wohler) relationship.

    Per Chen (1989): N_f = A / (Delta_sigma)^m

    Args:
        delta_sigma: Stress range in psi. Must be positive.
        A: S-N curve intercept, in psi raised to the power m, times cycles
            (A = N_f * delta_sigma^m), so that N_f comes out in cycles. Must
            be positive.
        m: S-N curve slope exponent (dimensionless). Must be positive.

    Returns:
        N_f: Number of cycles to failure (cycles).

    Raises:
        ValueError: If delta_sigma is not positive, or A or m is not positive.
    """
    _checks.require_positive("delta_sigma", delta_sigma)
    _checks.require_positive("A", A)
    _checks.require_positive("m", m)
    return _sn_curve.sn_cycles_to_failure(delta_sigma, _sn_curve.SNCurve(A, m))


def fatigue_life_years(
    n_f: float,
    cycles_per_year: float,
) -> float:
    """Convert cycles-to-failure to fatigue life in years.

    life = N_f / cycles_per_year

    Args:
        n_f: Cycles to failure from S-N curve, cycles.
        cycles_per_year: Annual cycle count from loading spectrum, cycles/year.

    Returns:
        Fatigue life in years.

    Raises:
        ValueError: If n_f or cycles_per_year is not positive and finite, or
            is missing (issue #320); the message names the argument.

    Reference: derived here, life = N_f / (cycles per year); cycles / (cycles/year)
    = years.
    """
    n_f = _checks.require_positive("n_f", n_f)
    cycles_per_year = _checks.require_positive("cycles_per_year", cycles_per_year)
    return n_f / cycles_per_year


def annual_fatigue_damage(
    n_applied: float,
    n_f: float,
) -> float:
    """Compute single-block Palmgren-Miner fatigue damage fraction.

    D = n_applied / N_f

    Args:
        n_applied: Number of cycles applied in the period, zero or more.
        n_f: Cycles to failure at the corresponding stress range, cycles.

    Returns:
        Damage fraction, dimensionless (D = 1.0 at failure).

    Raises:
        ValueError: If n_applied is negative, or n_f is not positive, or
            either is NaN, infinite or missing (issue #320); the message names
            the argument.

    Reference: derived here, the single-block Palmgren-Miner ratio
    D = n_applied / N_f (cycles / cycles).
    """
    n_applied = _checks.require_non_negative("n_applied", n_applied)
    n_f = _checks.require_positive("n_f", n_f)
    return n_applied / n_f


def accumulate_fatigue_damage(
    blocks: list[tuple[float, float]],
) -> float:
    """Accumulate Palmgren-Miner fatigue damage over multiple stress blocks.

    D_total = sum(n_i / N_fi) for all blocks.

    Args:
        blocks: List of (n_applied, n_f) tuples per stress block, both a
            number of cycles.

    Returns:
        Total accumulated damage fraction, dimensionless.

    Raises:
        ValueError: If a block's n_applied is negative or its n_f is not
            positive, or either is NaN, infinite or missing (issue #320); the
            message names the block, for example ``blocks[1] n_applied``.

    Reference: derived here, the linear Palmgren-Miner sum
    D = sum(n_i / N_fi), each term from :func:`annual_fatigue_damage`.
    """
    if isinstance(blocks, (str, bytes, bytearray)):
        raise ValueError("blocks must be a sequence of cycle pairs")
    fractions = []
    for i, (n_applied, n_f) in enumerate(blocks):
        _checks.require_non_negative(f"blocks[{i}] n_applied", n_applied)
        _checks.require_positive(f"blocks[{i}] n_f", n_f)
        fractions.append(annual_fatigue_damage(n_applied, n_f))
    return damage_sum(fractions)


def sweeney_effective_stress(
    sigma_hoop: float,
    sigma_axial: float,
) -> float:
    """Compute von Mises effective stress for HPHT wellhead per Sweeney (1991).

    For 15ksi subsea wellheads under biaxial loading:
      sigma_eff = sqrt(sigma_hoop^2 - sigma_hoop*sigma_axial + sigma_axial^2)

    Args:
        sigma_hoop: Hoop (circumferential) stress in psi.
        sigma_axial: Axial stress in psi.

    Returns:
        Effective (von Mises equivalent) stress in psi.
    """
    sigma_hoop = _checks.require_finite("sigma_hoop", sigma_hoop)
    sigma_axial = _checks.require_finite("sigma_axial", sigma_axial)
    val = sigma_hoop**2 - sigma_hoop * sigma_axial + sigma_axial**2
    return math.sqrt(val)


def viv_wellhead_fatigue_damage(
    viv_stress_range_psi: float,
    viv_frequency_hz: float,
    exposure_years: float,
    A: float,
    m: float,
) -> float:
    """Compute VIV-induced wellhead fatigue damage over an exposure period.

    Per Allen (1998), VIV causes sustained sinusoidal stress cycling:
      n_applied = viv_frequency_hz * exposure_years * seconds_per_year
      N_f = A / (delta_sigma)^m
      D = n_applied / N_f

    Args:
        viv_stress_range_psi: VIV-induced stress range at wellhead in psi.
        viv_frequency_hz: VIV frequency in Hz, zero or more.
        exposure_years: Duration of VIV exposure in years (one year is
            365.25 days of 86400 s), zero or more.
        A: S-N curve intercept, in psi raised to the power m, times cycles.
        m: S-N curve slope exponent (dimensionless).

    Returns:
        Accumulated fatigue damage fraction from VIV loading, dimensionless.

    Raises:
        ValueError: If viv_frequency_hz or exposure_years is negative, NaN,
            infinite or missing (issue #320), or the stress range, A or m is
            not positive and finite, even for zero exposure.
    """
    _checks.require_positive("viv_stress_range_psi", viv_stress_range_psi)
    _checks.require_positive("A", A)
    _checks.require_positive("m", m)
    viv_frequency_hz = _checks.require_non_negative("viv_frequency_hz", viv_frequency_hz)
    exposure_years = _checks.require_non_negative("exposure_years", exposure_years)
    n_applied = viv_frequency_hz * exposure_years * _SECONDS_PER_YEAR
    if n_applied == 0.0:
        return 0.0
    n_f = sn_cycles_to_failure(viv_stress_range_psi, A, m)
    return n_applied / n_f


def denison_conductor_tensioner_load(
    pretension_kips: float,
    viv_amplification: float,
    hydrodynamic_load_kips: float,
) -> float:
    """Compute conductor tensioner design load per Denison (1997) Mars TLP method.

    The tensioner must sustain pretension plus VIV-amplified hydrodynamic loading:
      T_design = pretension + viv_amplification * hydrodynamic_load

    Args:
        pretension_kips: Conductor tensioner pretension in kips.
        viv_amplification: Amplification factor on hydrodynamic load due to
            VIV (dimensionless).
        hydrodynamic_load_kips: Baseline hydrodynamic load per conductor in kips.

    Returns:
        Tensioner design load in kips.
    """
    pretension_kips = _checks.require_non_negative("pretension_kips", pretension_kips)
    viv_amplification = _checks.require_non_negative("viv_amplification", viv_amplification)
    hydrodynamic_load_kips = _checks.require_non_negative(
        "hydrodynamic_load_kips", hydrodynamic_load_kips
    )
    return pretension_kips + viv_amplification * hydrodynamic_load_kips


def britton_fatigue_life_multiplier(
    baseline_stiffness: float,
    reduced_stiffness: float,
    m: float,
) -> float:
    """Compute fatigue life improvement multiplier from flex joint stiffness reduction.

    Per Britton (1987), reducing flex joint rotational stiffness decreases bending
    stress at the wellhead. Since bending moment and stress are proportional to
    stiffness, the life multiplier follows from the S-N relationship:

      sigma_new / sigma_base = reduced_stiffness / baseline_stiffness
      multiplier = N_new / N_base = (sigma_base / sigma_new)^m
                 = (baseline_stiffness / reduced_stiffness)^m

    Args:
        baseline_stiffness: Original flex joint rotational stiffness, in any
            moment-per-angle unit (for example kip·ft/deg or N·m/rad); only
            the ratio to ``reduced_stiffness`` is used.
        reduced_stiffness: Improved (lower) flex joint stiffness, in the same
            unit as ``baseline_stiffness`` (for example kip·ft/deg). Must be
            positive.
        m: S-N curve slope exponent (dimensionless), positive and finite.

    Returns:
        Fatigue life multiplier, dimensionless (> 1 when reduced_stiffness <
        baseline_stiffness).

    Raises:
        ValueError: If baseline_stiffness, reduced_stiffness or m is not
            positive and finite, or is missing (issue #327); the message names
            the argument.
    """
    _checks.require_positive("baseline_stiffness", baseline_stiffness)
    _checks.require_positive("reduced_stiffness", reduced_stiffness)
    _checks.require_positive("m", m)
    return (baseline_stiffness / reduced_stiffness) ** m
