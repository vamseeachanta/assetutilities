### Calculations refuse bad input; the empty polynomial stub is removed

- Missing, NaN, infinite, zero, negative or out-of-range input now raises `ValueError` naming the
  argument in: `riser_viv.drag_coefficient_smooth_cylinder`, `viv_lock_in`,
  `drag_coefficient_bundle`; `riser_array.hydrodynamic_shadow_factor`, `check_minimum_spacing`;
  `riser_dynamics.smith_residual_collapse_factor`, `vandiver_added_mass_coefficient`;
  `wellhead_fatigue.annual_fatigue_damage`, `accumulate_fatigue_damage`, `fatigue_life_years`,
  `viv_wellhead_fatigue_damage`, `britton_fatigue_life_multiplier`;
  `tlp_well_system.wellhead_fatigue_accumulation`; `scr_fatigue.fatigue_damage_tdz`,
  `soil_interaction_fatigue_factor`; `drilling_riser.jacobsen_suppression_damage_ratio`,
  `kim_natural_frequency_with_pressure`; `lifecycle_cost.maintenance_cost_mtbf`,
  `effective_transit_days`; `pipeline_dnv.pressure_containment_check` (`P_li`);
  `casing_pipe.CasingPipeProperties` and `wall_thickness_for_design_pressure`
  (#319, #320, #321, #322, #323, #324, #325, #327, #328, #329, #330).
- Results for valid input do not change. Calls that returned a number for invalid input now raise:
  `drag_coefficient_bundle` with two or more risers and p/D outside its stated range [1.5, 4.0]
  (p/D = 1.0 gave 2.4); `vandiver_added_mass_coefficient` for any shape other than `"circular"`;
  `kim_natural_frequency_with_pressure` for a negative radicand (gave 0.0 Hz) or a zero weight or length
  (gave the vacuum frequency); `CasingPipeProperties` with a zero wall (burst rating 0.0) or a
  wall of OD/2 or more; `maintenance_cost_mtbf` with a zero MTBF (was `ZeroDivisionError`).
- `calculations.polynomial` (`Polynomial.evaluate_polynomial`, an empty stub that returned `None`)
  is removed; nothing called it (#331).
