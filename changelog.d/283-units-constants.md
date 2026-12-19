### Constants: units and references for the conversions, steel-grade lookup and seawater tool

- The 27 functions of `constants.conversions`, `constants.materials.get_steel_grade` and
  `constants.seawater_mcp.mcp_tool` now state the unit of every numeric argument and of the
  result, and a reference line, and are off the docstring-contract allow-list (#283).
  Docstrings only; no numerical change. The psi-per-MPa factor is 4.2e-8 high (#332) and
  `depth_to_pressure_kpa` accepts a negative depth (#333); both are noted in the docstrings.
