### Calculations: units and references for the riser, VIV and fatigue functions

- 36 functions in `riser_viv`, `riser_viv_mcp`, `riser_dynamics`, `riser_array`,
  `drilling_riser`, `drilling_riser_integrity`, `scr_fatigue`, `tlp_well_system` and
  `wellhead_fatigue` now state the unit of every numeric argument and of the result, and a
  reference line, and are off the docstring-contract allow-list (#283). Docstrings only;
  no numerical change.
- `riser_viv.riser_natural_frequency` (#317) and `riser_dynamics.crossflow_psd_amplitude`
  (#318) stay on the list: their units do not balance. Their docstrings now carry a units
  warning.
