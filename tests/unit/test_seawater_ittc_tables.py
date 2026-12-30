# ABOUTME: Seawater density and viscosity against the ITTC 7.5-02-01-03 tables (#275).
# ABOUTME: Range refusal of the three library functions.
"""Comparator: ITTC Recommended Procedure 7.5-02-01-03 Rev 02 (2011), "Fresh Water
and Seawater Properties", https://www.ittc.info/media/4048/75-02-01-03.pdf

- Table 3 (p. 8): standard seawater, absolute salinity 35.16504 g/kg, 1 to 30 degC.
- Table 4 (p. 11): 15 degC, absolute salinity 10 to 40 g/kg.

The tables use TEOS-10 density. EOS-80 takes practical salinity (SP).
For this comparison we assume zero absolute salinity anomaly, so absolute
salinity (SA) equals reference salinity (SR). Inverting the reference scale
then gives SP = SA x 35 / 35.16504 (ITTC §3, Equations 3 and 4).
"""

import math

import pytest

from assetutilities.constants.seawater import (
    seawater_density,
    seawater_dynamic_viscosity,
    seawater_kinematic_viscosity,
)

# temperature degC, absolute salinity g/kg, density kg/m3, dynamic Pa s, kinematic m2/s
TABLE_3 = [
    (1, 35.16504, 1028.0941, 0.001843, 1.7926e-6),
    (5, 35.16504, 1027.7225, 0.001620, 1.5762e-6),
    (10, 35.16504, 1027.0000, 0.001397, 1.3604e-6),
    (15, 35.16504, 1026.0210, 0.001220, 1.1892e-6),
    (20, 35.16504, 1024.8103, 0.001077, 1.0508e-6),
    (25, 35.16504, 1023.3873, 0.000959, 9.3713e-7),
    (30, 35.16504, 1021.7694, 0.000861, 8.4253e-7),
]
TABLE_4 = [
    (15, 10, 1006.7950, 0.001159, 1.1512e-6),
    (15, 20, 1014.4192, 0.001182, 1.1653e-6),
    (15, 30, 1022.0628, 0.001207, 1.1807e-6),
    (15, 35, 1025.8944, 0.001220, 1.1889e-6),
    (15, 40, 1029.7328, 0.001233, 1.1974e-6),
]
FUNCTIONS = [seawater_density, seawater_dynamic_viscosity, seawater_kinematic_viscosity]


@pytest.mark.parametrize("t, sa, rho, mu, nu", TABLE_3 + TABLE_4)
def test_ittc_table_point(t, sa, rho, mu, nu):
    assert seawater_density(t, sa * 35 / 35.16504) == pytest.approx(rho, abs=0.06)
    assert seawater_density(t, sa) == pytest.approx(rho, abs=0.11)
    assert seawater_dynamic_viscosity(t, sa) == pytest.approx(mu, rel=1e-3)
    assert seawater_kinematic_viscosity(t, sa) == pytest.approx(nu, rel=1e-3)


@pytest.mark.parametrize("function", FUNCTIONS)
@pytest.mark.parametrize(
    "t, s, field",
    [
        (-0.1, 35, "temperature_c"),
        (40.1, 35, "temperature_c"),
        (math.nan, 35, "temperature_c"),
        (15, -0.1, "salinity_ppt"),
        (15, 42.1, "salinity_ppt"),
        (15, math.nan, "salinity_ppt"),
    ],
)
def test_out_of_range_input_is_refused(function, t, s, field):
    with pytest.raises(ValueError, match=field):
        function(t, s)


@pytest.mark.parametrize("function", FUNCTIONS)
@pytest.mark.parametrize("t, s", [(0, 0), (0, 42), (40, 0), (40, 42)])
def test_range_limits_are_accepted(function, t, s):
    assert function(t, s) > 0


def test_ittc_salinity_assumption():
    # The first TEOS-10 gsw_SA_from_SP sample has a nonzero anomaly.
    # https://www.teos-10.org/pubs/gsw/html/gsw_SA_from_SP.html
    sp_zero_anomaly = 34.711778344814114 * 35 / 35.16504
    assert sp_zero_anomaly == pytest.approx(34.548865637, abs=1e-9)
    assert sp_zero_anomaly != pytest.approx(34.5487, abs=1e-6)
    basis = " ".join(__doc__.split())
    assert "zero absolute salinity anomaly" in basis
    assert "Equations 3 and 4" in basis
