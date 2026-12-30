# ABOUTME: Unit conversion functions for engineering quantities.
# ABOUTME: All conversions are exact or traceable to NIST / SI definitions.

"""Finite conversions. Forces, distances and gauge pressures may be signed.

Mass is non-negative. Temperatures are absolute readings with a lower limit
of 0 K, -273.15 °C or -459.67 °F. Supply real scalars, numeric NumPy
arrays or numeric pandas Series, Index or DataFrame inputs. Invalid inputs
raise ValueError.
"""
from numbers import Number

from assetutilities.constants._numeric import check_magnitude as _check_magnitude
from assetutilities.constants import RHO_SEAWATER, G


def _magnitude(name, value, minimum=None):
    """Promote before checking limits so NumPy cannot round the limit down."""
    if isinstance(value, Number):
        # Check the original scalar type before float() can erase it.
        _check_magnitude(name, value)
        value = float(value)
        if minimum is None:
            return value
    else:
        import numpy as np

        if isinstance(value, np.ndarray):
            if value.dtype.kind in "iuf":
                value = value.astype(np.result_type(value.dtype, np.float64), copy=False)
        else:
            import pandas as pd

            if not isinstance(value, (pd.Series, pd.Index, pd.DataFrame)):
                _check_magnitude(name, value, minimum)
                raise ValueError(f"{name} must be a real scalar or numeric array")
            # Check each column before casting can turn flags or dates into numbers.
            dtypes = value.dtypes if isinstance(value, pd.DataFrame) else [value.dtype]
            if any(dtype.kind not in "iuf" for dtype in dtypes):
                raise ValueError(f"{name} must hold real numbers")
            value = value.astype(np.float64)
    _check_magnitude(name, value, minimum)
    return value


# ---------------------------------------------------------------------------
# Pressure conversions
# Reference: NIST SP 811; 1 psi = 6894.757293... Pa (exact)
# ---------------------------------------------------------------------------

# 1 psi = 1 lbf/in^2 = (0.45359237 kg * 9.80665 m/s^2) / (0.0254 m)^2
#       = 4.4482216152605 N / 6.4516e-4 m^2 = 6894.757293168361 Pa,
# from the exact definitions of the international pound (0.45359237 kg),
# standard gravity (9.80665 m/s^2) and the international inch (0.0254 m).
# Until #332 the factor was the rounded literal 145.0377438 psi/MPa, 4.2e-8 high.
_PA_PER_PSI = 0.45359237 * 9.80665 / 0.0254**2   # 6894.757293168361 Pa/psi
_MPA_PER_PSI = _PA_PER_PSI / 1.0e6                # 6.894757293168361e-3 MPa/psi
_PSI_PER_MPA = 1.0e6 / _PA_PER_PSI                # 145.03773773020922 psi/MPa


def psi_to_mpa(psi: float) -> float:
    """Convert pounds per square inch to megapascals.

    Args:
        psi: Pressure in psi.

    Returns:
        Pressure in MPa.

    Reference: NIST SP 811 (named in the section header above):
    1 psi = 6894.757293 Pa, from 1 lbf = 4.4482216152605 N and 1 in = 0.0254 m.
    The factor is computed from those exact definitions (issue #332):
    145.03773773 psi per MPa.
    """
    psi = _magnitude("psi", psi)
    return psi * _MPA_PER_PSI


def mpa_to_psi(mpa: float) -> float:
    """Convert megapascals to pounds per square inch.

    Args:
        mpa: Pressure in MPa.

    Returns:
        Pressure in psi.

    Reference: NIST SP 811 (named in the section header above):
    1 psi = 6894.757293 Pa, from 1 lbf = 4.4482216152605 N and 1 in = 0.0254 m.
    The factor is computed from those exact definitions (issue #332):
    145.03773773 psi per MPa.
    """
    mpa = _magnitude("mpa", mpa)
    return mpa * _PSI_PER_MPA


def bar_to_mpa(bar: float) -> float:
    """Convert bar to megapascals. 1 bar = 0.1 MPa (exact).

    Args:
        bar: Pressure in bar.

    Returns:
        Pressure in MPa.

    Reference: 1 bar = 1e5 Pa = 0.1 MPa (exact, SI definition of the bar).
    """
    bar = _magnitude("bar", bar)
    return bar * 0.1


def mpa_to_bar(mpa: float) -> float:
    """Convert megapascals to bar. 1 MPa = 10 bar (exact).

    Args:
        mpa: Pressure in MPa.

    Returns:
        Pressure in bar.

    Reference: 1 bar = 1e5 Pa = 0.1 MPa (exact, SI definition of the bar).
    """
    mpa = _magnitude("mpa", mpa)
    return mpa * 10.0


def kpa_to_psi(kpa: float) -> float:
    """Convert kilopascals to pounds per square inch.

    Args:
        kpa: Pressure in kPa.

    Returns:
        Pressure in psi.

    Reference: NIST SP 811 (named in the section header above):
    1 psi = 6894.757293 Pa, from 1 lbf = 4.4482216152605 N and 1 in = 0.0254 m.
    The factor is computed from those exact definitions (issue #332):
    145.03773773 psi per MPa.
    """
    kpa = _magnitude("kpa", kpa)
    return mpa_to_psi(kpa / 1000.0)


def psi_to_kpa(psi: float) -> float:
    """Convert pounds per square inch to kilopascals.

    Args:
        psi: Pressure in psi.

    Returns:
        Pressure in kPa.

    Reference: NIST SP 811 (named in the section header above):
    1 psi = 6894.757293 Pa, from 1 lbf = 4.4482216152605 N and 1 in = 0.0254 m.
    The factor is computed from those exact definitions (issue #332):
    145.03773773 psi per MPa.
    """
    return psi_to_mpa(psi) * 1000.0


# ---------------------------------------------------------------------------
# Length conversions
# Reference: 1 international foot = 0.3048 m (exact, ISO 31-1)
# ---------------------------------------------------------------------------

_M_PER_FT = 0.3048    # exact
_FT_PER_M = 1.0 / _M_PER_FT

_MM_PER_INCH = 25.4   # exact
_INCH_PER_MM = 1.0 / _MM_PER_INCH


def ft_to_m(ft: float) -> float:
    """Convert feet to metres.

    Args:
        ft: Length in ft.

    Returns:
        Length in m.

    Reference: 1 international foot = 0.3048 m (exact), ISO 31-1 as named in the
    section header above.
    """
    ft = _magnitude("ft", ft)
    return ft * _M_PER_FT


def m_to_ft(m: float) -> float:
    """Convert metres to feet.

    Args:
        m: Length in m.

    Returns:
        Length in ft.

    Reference: 1 international foot = 0.3048 m (exact), ISO 31-1 as named in the
    section header above.
    """
    m = _magnitude("m", m)
    return m * _FT_PER_M


def inch_to_mm(inch: float) -> float:
    """Convert inches to millimetres.

    Args:
        inch: Length in inches.

    Returns:
        Length in mm.

    Reference: 1 inch = 25.4 mm (exact), the international inch.
    """
    inch = _magnitude("inch", inch)
    return inch * _MM_PER_INCH


def mm_to_inch(mm: float) -> float:
    """Convert millimetres to inches.

    Args:
        mm: Length in mm.

    Returns:
        Length in inches.

    Reference: 1 inch = 25.4 mm (exact), the international inch.
    """
    mm = _magnitude("mm", mm)
    return mm * _INCH_PER_MM


# ---------------------------------------------------------------------------
# Force conversions
# Reference: 1 lbf = 4.4482216152605 N (exact, NIST)
#            1 kip = 1000 lbf
# ---------------------------------------------------------------------------

_N_PER_LBF = 4.4482216152605
_LBF_PER_N = 1.0 / _N_PER_LBF
_KN_PER_KIP = _N_PER_LBF   # 1 kip = 1000 lbf; 1 kip/kN = 4.4482... kN/kip


def n_to_kn(n: float) -> float:
    """Convert newtons to kilonewtons.

    Args:
        n: Force in N.

    Returns:
        Force in kN.

    Reference: SI prefix k = 1000 (exact).
    """
    n = _magnitude("n", n)
    return n / 1000.0


def kn_to_n(kn: float) -> float:
    """Convert kilonewtons to newtons.

    Args:
        kn: Force in kN.

    Returns:
        Force in N.

    Reference: SI prefix k = 1000 (exact).
    """
    kn = _magnitude("kn", kn)
    return kn * 1000.0


def n_to_lbf(n: float) -> float:
    """Convert newtons to pound-force.

    Args:
        n: Force in N.

    Returns:
        Force in lbf.

    Reference: 1 lbf = 4.4482216152605 N (exact), NIST as named in the section
    header above.
    """
    n = _magnitude("n", n)
    return n * _LBF_PER_N


def lbf_to_n(lbf: float) -> float:
    """Convert pound-force to newtons.

    Args:
        lbf: Force in lbf.

    Returns:
        Force in N.

    Reference: 1 lbf = 4.4482216152605 N (exact), NIST as named in the section
    header above.
    """
    lbf = _magnitude("lbf", lbf)
    return lbf * _N_PER_LBF


def kn_to_kip(kn: float) -> float:
    """Convert kilonewtons to kips (1 kip = 1000 lbf = 4.44822 kN).

    Args:
        kn: Force in kN.

    Returns:
        Force in kips.

    Reference: 1 lbf = 4.4482216152605 N (exact), NIST as named in the section
    header above. 1 kip = 1000 lbf.
    """
    kn = _magnitude("kn", kn)
    return kn / _KN_PER_KIP


def kip_to_kn(kip: float) -> float:
    """Convert kips to kilonewtons.

    Args:
        kip: Force in kips.

    Returns:
        Force in kN.

    Reference: 1 lbf = 4.4482216152605 N (exact), NIST as named in the section
    header above. 1 kip = 1000 lbf.
    """
    kip = _magnitude("kip", kip)
    return kip * _KN_PER_KIP


# ---------------------------------------------------------------------------
# Mass conversions
# Reference: 1 lb = 0.45359237 kg (exact, NIST)
#            1 metric tonne = 1000 kg (exact)
#            1 short ton = 2000 lb
# ---------------------------------------------------------------------------

_KG_PER_LB = 0.45359237
_LB_PER_KG = 1.0 / _KG_PER_LB
_KG_PER_SHORT_TON = 2000.0 * _KG_PER_LB  # 907.18474 kg


def kg_to_lb(kg: float) -> float:
    """Convert kilograms to pounds.

    Args:
        kg: Mass in kg.

    Returns:
        Mass in lb.

    Reference: 1 lb = 0.45359237 kg (exact), NIST as named in the section header
    above.
    """
    kg = _magnitude("kg", kg, minimum=0)
    return kg * _LB_PER_KG


def lb_to_kg(lb: float) -> float:
    """Convert pounds to kilograms.

    Args:
        lb: Mass in lb.

    Returns:
        Mass in kg.

    Reference: 1 lb = 0.45359237 kg (exact), NIST as named in the section header
    above.
    """
    lb = _magnitude("lb", lb, minimum=0)
    return lb * _KG_PER_LB


def kg_to_tonne(kg: float) -> float:
    """Convert kilograms to metric tonnes.

    Args:
        kg: Mass in kg.

    Returns:
        Mass in tonnes.

    Reference: 1 tonne = 1000 kg (exact).
    """
    kg = _magnitude("kg", kg, minimum=0)
    return kg / 1000.0


def tonne_to_kg(tonne: float) -> float:
    """Convert metric tonnes to kilograms.

    Args:
        tonne: Mass in tonnes.

    Returns:
        Mass in kg.

    Reference: 1 tonne = 1000 kg (exact).
    """
    tonne = _magnitude("tonne", tonne, minimum=0)
    return tonne * 1000.0


def tonne_to_short_ton(tonne: float) -> float:
    """Convert metric tonnes to short tons (US tons).

    Args:
        tonne: Mass in tonnes.

    Returns:
        Mass in short tons (2000 lb each).

    Reference: 1 short ton = 2000 lb = 907.18474 kg (exact), from 1 lb = 0.45359237 kg
    (NIST, as named in the section header above).
    """
    return tonne_to_kg(tonne) / _KG_PER_SHORT_TON


def short_ton_to_tonne(short_ton: float) -> float:
    """Convert short tons (US tons) to metric tonnes.

    Args:
        short_ton: Mass in short tons (2000 lb each).

    Returns:
        Mass in tonnes.

    Reference: 1 short ton = 2000 lb = 907.18474 kg (exact), from 1 lb = 0.45359237 kg
    (NIST, as named in the section header above).
    """
    short_ton = _magnitude("short_ton", short_ton, minimum=0)
    return short_ton * _KG_PER_SHORT_TON / 1000.0


# ---------------------------------------------------------------------------
# Temperature conversions
# Reference: T(°F) = T(°C) * 9/5 + 32; T(K) = T(°C) + 273.15
# ---------------------------------------------------------------------------

def celsius_to_fahrenheit(celsius: float) -> float:
    """Convert degrees Celsius to Fahrenheit.

    Args:
        celsius: Temperature in degrees Celsius.

    Returns:
        Temperature in degrees Fahrenheit.

    Reference: T(°F) = T(°C) * 9/5 + 32, as stated in the section header above
    (definition of the Fahrenheit scale).
    """
    celsius = _magnitude("celsius", celsius, minimum=-273.15)
    return celsius * 9.0 / 5.0 + 32.0


def fahrenheit_to_celsius(fahrenheit: float) -> float:
    """Convert degrees Fahrenheit to Celsius.

    Args:
        fahrenheit: Temperature in degrees Fahrenheit.

    Returns:
        Temperature in degrees Celsius.

    Reference: T(°F) = T(°C) * 9/5 + 32, as stated in the section header above
    (definition of the Fahrenheit scale).
    """
    fahrenheit = _magnitude("fahrenheit", fahrenheit, minimum=-459.67)
    return (fahrenheit - 32.0) * 5.0 / 9.0


def celsius_to_kelvin(celsius: float) -> float:
    """Convert degrees Celsius to Kelvin.

    Args:
        celsius: Temperature in degrees Celsius.

    Returns:
        Temperature in K (kelvin).

    Reference: T(K) = T(°C) + 273.15, as stated in the section header above
    (definition of the Celsius scale).
    """
    celsius = _magnitude("celsius", celsius, minimum=-273.15)
    return celsius + 273.15


def kelvin_to_celsius(kelvin: float) -> float:
    """Convert Kelvin to degrees Celsius.

    Args:
        kelvin: Temperature in K (kelvin).

    Returns:
        Temperature in degrees Celsius.

    Reference: T(K) = T(°C) + 273.15, as stated in the section header above
    (definition of the Celsius scale).
    """
    kelvin = _magnitude("kelvin", kelvin, minimum=0)
    return kelvin - 273.15


# ---------------------------------------------------------------------------
# Offshore utility
# ---------------------------------------------------------------------------

def depth_to_pressure_kpa(depth_m: float) -> float:
    """Return gauge hydrostatic pressure (kPa) at given seawater depth.

    Uses standard seawater density (1025 kg/m³) and g = 9.81 m/s².
    Result is gauge pressure (zero at surface): kg/m³ * m/s² * m = Pa,
    divided by 1000 for kPa.

    Args:
        depth_m: Water depth below the surface in m. Zero or positive and
            finite.

    Returns:
        Gauge hydrostatic pressure in kPa.

    Raises:
        ValueError: If depth_m is missing, negative, NaN or infinite
            (issue #333); the message names depth_m.

    Reference: DNV-RP-C205 Section 3.
    """
    depth_m = _magnitude("depth_m", depth_m, minimum=0)
    return RHO_SEAWATER * G * depth_m / 1000.0
