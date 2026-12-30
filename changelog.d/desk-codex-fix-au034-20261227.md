### Correction to the seawater viscosity comparison in #295

- At 15 °C and 35 g/kg, ITTC 7.5-02-01-03 Rev 02, Table 4 gives 1025.8944 kg/m³,
  0.001220 Pa·s and 1.1889e-6 m²/s. The kinematic viscosity changed from
  1.1582308e-6 m²/s (-2.58%) to 1.18896494e-6 m²/s (+0.00546%) in #295.
  The earlier entry incorrectly linked the former dynamic viscosity factor
  to the tabulated kinematic viscosity.
- The closed-form examples use extended coefficients from OpenPNM 3.4.1.
  The rounded coefficients in Sharqawy et al. (2010) give a different result
  at the precision used in the fixture.
