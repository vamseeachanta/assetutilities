# ABOUTME: Seawater density and viscosity as functions of temperature and salinity.
# ABOUTME: Density: UNESCO 1980 (EOS-80) at 0 dbar. Viscosity: Sharqawy et al. 2010, Eq. 22.

"""Seawater property functions for offshore engineering calculations.

Density uses a simplified form of the UNESCO 1980 international equation of
state for seawater (IES 80), valid for:
  - Temperature: 0°C to 40°C
  - Salinity:    0 to 42 ppt (g/kg)
  - Pressure:    surface (0 dbar)

Viscosity uses the Sharqawy, Lienhard and Zubair (2010) correlation, checked
against the ITTC 7.5-02-01-03 (2011) seawater table at 15 °C and 35 g/kg.

References:
    Fofonoff & Millard (1983). "Algorithms for the Computation of Fundamental
    Properties of Seawater." UNESCO Technical Papers in Marine Science No. 44.

    Sharqawy, Lienhard & Zubair (2010). "Thermophysical properties of
    seawater." Desalination and Water Treatment 16, 354-380.

    ITTC (2011). "ITTC Recommended Procedures and Guidelines: Fresh Water
    and Seawater Properties." ITTC 7.5-02-01-03 Rev 02.
"""


def seawater_density(temperature_c: float, salinity_ppt: float) -> float:
    """Return seawater density in kg/m³ at the given temperature and salinity.

    Uses the simplified UNESCO 1980 surface-pressure equation of state for
    seawater (IES 80), valid at 0 dbar (sea surface).

    Args:
        temperature_c:  Water temperature in degrees Celsius (0 to 40 °C).
        salinity_ppt:   Practical salinity in parts per thousand (0 to 42 ppt).

    Returns:
        Density in kg/m³.

    References:
        Fofonoff & Millard (1983), UNESCO Technical Papers No. 44.
    """
    t = temperature_c
    s = salinity_ppt

    # Pure water density (IES 80, Eq. 13)
    rho_w = (
        999.842594
        + 6.793952e-2 * t
        - 9.095290e-3 * t ** 2
        + 1.001685e-4 * t ** 3
        - 1.120083e-6 * t ** 4
        + 6.536332e-9 * t ** 5
    )

    # Salinity correction terms (IES 80, Eq. 13 continued)
    a = (
        8.24493e-1
        - 4.0899e-3 * t
        + 7.6438e-5 * t ** 2
        - 8.2467e-7 * t ** 3
        + 5.3875e-9 * t ** 4
    )
    b = -5.72466e-3 + 1.0227e-4 * t - 1.6546e-6 * t ** 2
    c = 4.8314e-4

    return float(rho_w + a * s + b * s ** 1.5 + c * s ** 2)


def seawater_dynamic_viscosity(
    temperature_c: float, salinity_ppt: float
) -> float:
    """Return seawater dynamic viscosity in Pa·s at the given temperature and salinity.

    Sharqawy, Lienhard and Zubair (2010), Eq. (22), at atmospheric pressure:

        μ_w  = 4.2844324477e-5 + 1 / (0.157003865 (t + 64.992620050)² - 91.296496657)
        μ_sw = μ_w (1 + A S + B S²)
        A = 1.5409136040 + 1.9981117208e-2 t - 9.5203865864e-5 t²
        B = 7.9739318223 - 7.5614568881e-2 t + 4.7237011074e-4 t²

    with t in °C and S as a mass fraction (kg/kg). The paper states an accuracy
    of ±1.5 % for 0–180 °C and 0–150 g/kg. At 15 °C and 35 g/kg the result
    divided by :func:`seawater_density` is 1.1890e-6 m²/s, 0.06 % above the
    ITTC 7.5-02-01-03 table value of 1.1883e-6 m²/s.

    Correction (#285): this function previously applied ``1 + 0.001270 S``,
    which returned 1.1883e-3 Pa·s at 15 °C and 35 g/kg, the ITTC *kinematic*
    viscosity value read as a dynamic viscosity. Kinematic viscosity at that
    point was 2.5 % low.

    Args:
        temperature_c:  Water temperature in degrees Celsius (0 to 40 °C).
        salinity_ppt:   Absolute salinity in g/kg (0 to 42 g/kg).

    Returns:
        Dynamic viscosity in Pa·s.

    References:
        Sharqawy, M. H., Lienhard V, J. H., Zubair, S. M. (2010). "Thermophysical
        properties of seawater: a review of existing correlations and data."
        Desalination and Water Treatment 16, 354–380, Eq. (22).
        ITTC (2011), "Fresh Water and Seawater Properties," 7.5-02-01-03 Rev 02.
    """
    t = temperature_c
    s = salinity_ppt / 1000.0  # g/kg -> kg/kg

    # Pure water dynamic viscosity (Sharqawy et al. 2010, Eq. 22)
    mu_w = 4.2844324477e-5 + 1.0 / (
        1.5700386464e-1 * (t + 6.4992620050e1) ** 2 - 9.1296496657e1
    )

    # Salinity correction (Sharqawy et al. 2010, Eq. 22)
    a = 1.5409136040 + 1.9981117208e-2 * t - 9.5203865864e-5 * t ** 2
    b = 7.9739318223 - 7.5614568881e-2 * t + 4.7237011074e-4 * t ** 2

    return float(mu_w * (1.0 + a * s + b * s ** 2))


def seawater_kinematic_viscosity(
    temperature_c: float, salinity_ppt: float
) -> float:
    """Return seawater kinematic viscosity in m²/s at the given temperature and salinity.

    Computed as ν = μ / ρ using the dynamic viscosity and density functions
    defined in this module.

    Args:
        temperature_c:  Water temperature in degrees Celsius (0 to 40 °C).
        salinity_ppt:   Practical salinity in parts per thousand (0 to 42 ppt).

    Returns:
        Kinematic viscosity in m²/s.
    """
    mu = seawater_dynamic_viscosity(
        temperature_c=temperature_c, salinity_ppt=salinity_ppt
    )
    rho = seawater_density(
        temperature_c=temperature_c, salinity_ppt=salinity_ppt
    )
    return float(mu / rho)
