# assetutilities API Reference

Auto-generated from source docstrings.

## Gallery

<a href="gallery/">Open the library demonstration gallery</a> for synthetic
calculation routines, visualization templates, traceable units and workflow
result envelopes. See the [gallery guide](gallery-guide.md) for build instructions,
sources, a worked example and limitations.

## Seawater viscosity

`assetutilities.constants.seawater.seawater_dynamic_viscosity` uses
[Sharqawy et al. (2010), Table 5](https://web.mit.edu/lienhard/www/papers/journal/Thermophysical_properties_of_seawater-DWT-16-354-2010.pdf#page=11).
Equation (23) gives pure-water viscosity. Equation (22) applies the salinity
correction with salinity expressed as a mass fraction.

The calculation and the three closed-form MCP examples use the ten extended
coefficients in [OpenPNM 3.4.1](https://pypi.org/project/openpnm/3.4.1/),
`openpnm.models.phase.viscosity.water_correlation`. AssetUtilities evaluates
the salinity terms A and B in degrees Celsius. OpenPNM evaluates them in kelvin.

At 0 °C and zero salinity the extended coefficients give 0.00179141946280 Pa·s.
The paper’s rounded coefficients give 0.00179144382449 Pa·s. The relative
difference of 1.36e-5 exceeds the fixture’s arithmetic tolerance of 1e-9.

## Engine

::: assetutilities.engine
    options:
      docstring_style: google
      show_source: true
      show_root_heading: true
