- `wall_thickness_for_design_pressure` raises a `ValueError` when the required
  wall is half the OD or more (design pressure at or above 0.875 Yp) instead of
  returning a wall that leaves no bore (#374).
