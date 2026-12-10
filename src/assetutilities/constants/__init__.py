# ABOUTME: Shared engineering constants for offshore/structural calculations.
# ABOUTME: Sources: API RP 2A, DNV-RP-C205, EN 1993, ASTM, ISO 80000-3.

import math

# ---------------------------------------------------------------------------
# Mathematical / fundamental
# ---------------------------------------------------------------------------

PI = math.pi          # dimensionless
E = math.e            # dimensionless (Euler's number)

# ---------------------------------------------------------------------------
# Physical constants
# ---------------------------------------------------------------------------

G = 9.81              # m/s² — gravitational acceleration (nominal)
G_PRECISE = 9.80665   # m/s² — standard gravity (ISO 80000-3)

STD_ATMOSPHERE_KPA = 101.325  # kPa — standard atmosphere (ISO 2533 / ICAO)

# ---------------------------------------------------------------------------
# Fluid properties — seawater
# Reference: API RP 2A-WSD, DNV-RP-C205 Section 3
# ---------------------------------------------------------------------------

RHO_SEAWATER = 1025.0    # kg/m³ — at 15°C, salinity 35 ppt
RHO_FRESHWATER = 1000.0  # kg/m³ — at 4°C

# Crude oil density range (light to heavy crude)
RHO_CRUDE_OIL_MIN = 700.0   # kg/m³ — light crude / condensate
RHO_CRUDE_OIL_MAX = 900.0   # kg/m³ — heavy crude

# ---------------------------------------------------------------------------
# Steel material properties
# References: EN 10025-2, ASTM A36, API 5L, EN 1993-1-1
# ---------------------------------------------------------------------------

E_STEEL = 207e9       # Pa  — Young's modulus (carbon steel)
NU_STEEL = 0.30       # —   — Poisson's ratio
RHO_STEEL = 7850.0    # kg/m³ — density
ALPHA_STEEL = 11.7e-6 # /°C  — coefficient of thermal expansion (EN 1993)
G_STEEL = E_STEEL / (2.0 * (1.0 + NU_STEEL))  # Pa — shear modulus

# Grade strengths (SMYS/SMTS) are NOT shipped here (issue #225): assetutilities
# is generic, so callers pass yield/tensile strengths in from their own materials
# table. The former FY_* names (FY_A36, FY_A572_GR50, FY_X42 ... FY_X80) still
# resolve through the deprecated module __getattr__ below until 0.3.0.

# ---------------------------------------------------------------------------
# Concrete properties
# Reference: EN 1992-1-1, DNV-OS-J101
# ---------------------------------------------------------------------------

RHO_CONCRETE_NORMAL = 2400.0  # kg/m³ — normal weight reinforced concrete
RHO_CONCRETE_MARINE = 2250.0  # kg/m³ — marine weight coating concrete

# ---------------------------------------------------------------------------
# Offshore-specific derived constants
# Reference: API RP 2A-WSD, DNV-RP-C205
# ---------------------------------------------------------------------------

# Hydrostatic pressure gradient in seawater (gauge)
SEAWATER_PRESSURE_GRADIENT = RHO_SEAWATER * G / 1000.0  # kPa/m

# Design wave heights for API/DNV return periods (indicative; site-specific)
# 100-year return period — open-ocean reference values
WAVE_HEIGHT_100YR_GULF_M = 12.2   # m — Gulf of Mexico reference (API RP 2A)
WAVE_HEIGHT_100YR_NORTHSEA_M = 30.0  # m — northern North Sea reference

# Still-water level design variation (indicative)
STORM_SURGE_MAX_M = 3.0    # m — maximum storm surge allowance (site-specific)
TIDE_RANGE_MAX_M = 5.0     # m — maximum tidal range allowance (site-specific)


def __getattr__(name: str):
    """Deprecated FY_* steel-grade yield strengths (PEP 562 lazy shim, issue #225)."""
    if name.startswith("FY_"):
        from assetutilities.constants import _legacy_steel_grades as legacy

        if name in legacy.LEGACY_FY_PA:
            legacy.warn_deprecated(
                f"assetutilities.constants.{name}",
                "Pass the yield strength in from your project's materials table.",
            )
            return legacy.LEGACY_FY_PA[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
