# ABOUTME: Singleton pint UnitRegistry with custom engineering unit definitions.
# ABOUTME: Provides energy (BOE, MCF, MMBTU, etc.) and offshore (ksi) units.

import threading

import pint

_registry: pint.UnitRegistry | None = None
_lock = threading.Lock()


#: Gross heat content of dry natural gas behind the MCF and SCF family, Btu per cubic foot.
#: US EIA, Monthly Energy Review, September 2026, Table A4 (p. 231), "Approximate Heat
#: Content of Natural Gas": 1,036 for 2025 (preliminary), the same value for dry
#: production and for total consumption. EIA revises the table each year.
#: https://www.eia.gov/totalenergy/data/monthly/pdf/mer_A_FULL.pdf
GAS_HEAT_CONTENT_BTU_PER_CF = 1036


def _define_custom_units(ureg: pint.UnitRegistry) -> None:
    """Register temperature, energy and offshore units on a Pint UnitRegistry.

    The gas units (MCF, SCF, MMCF, BCF, TCF) are energy equivalents at
    ``GAS_HEAT_CONTENT_BTU_PER_CF``, not volumes.
    """

    # Pint uses kelvin for both points and differences. Keep the latter signed.
    # Use kelvin as the direct reference so Pint can combine these intervals
    # with offset temperatures (Celsius and Fahrenheit).
    # Keep a reading distinct from the kelvin in coefficients such as J/K.
    ureg.define("reading_kelvin = kelvin")
    ureg.define("delta_kelvin = kelvin = delta_K")
    ureg.define("delta_degree_Rankine = 5 / 9 * kelvin = delta_degR")
    ureg.define("delta_millikelvin = 1e-3 * kelvin = delta_mK")

    # BOE: 26 U.S.C. 45K(d)(5), a Btu content of 5.8 million.
    # https://www.law.cornell.edu/uscode/text/26/45K
    ureg.define("barrel_of_oil_equivalent = 5.8e6 * BTU = BOE")

    # MCF and SCF: EIA Table A4, see GAS_HEAT_CONTENT_BTU_PER_CF. MMCF, BCF and TCF
    # are decimal multiples of MCF.
    ureg.define(f"thousand_cubic_feet = {GAS_HEAT_CONTENT_BTU_PER_CF}e3 * BTU = MCF")
    ureg.define("MMCF = 1000 * MCF")
    ureg.define("BCF = 1e6 * MCF")
    ureg.define("TCF = 1e9 * MCF")
    ureg.define(f"standard_cubic_foot = {GAS_HEAT_CONTENT_BTU_PER_CF} * BTU = SCF")

    # MMBTU: decimal multiple of the BTU.
    ureg.define("MMBTU = 1e6 * BTU")

    # therm: US EIA, Units and calculators explained, 1 therm = 100,000 Btu.
    # https://www.eia.gov/energyexplained/units-and-calculators/
    ureg.define("therm = 1e5 * BTU")

    # TOE: Eurostat, Glossary: Tonnes of oil equivalent (toe), 41.868 GJ, which is
    # 3.9683e7 Btu; the coded value is rounded and 0.008 % lower.
    # https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Glossary:Tonnes_of_oil_equivalent_(toe)
    ureg.define("tonne_of_oil_equivalent = 3.968e7 * BTU = TOE")

    # Offshore units - ksi is already in pint as kip_per_square_inch,
    # so we skip defining it here.


def get_registry() -> pint.UnitRegistry:
    """Return the singleton UnitRegistry with custom engineering units.

    Thread-safe. The registry is created once and reused for all subsequent
    calls.
    """
    global _registry
    if _registry is None:
        with _lock:
            if _registry is None:
                ureg = pint.UnitRegistry()
                _define_custom_units(ureg)
                _registry = ureg
    return _registry
