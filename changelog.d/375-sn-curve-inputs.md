- `sn_cycles_to_failure` refuses booleans, None and strings as the stress range
  or curve constants, and accepts NumPy scalars, through the shared checks (#375).
  The shared checks also refuse NumPy durations and dates (`timedelta64`,
  `datetime64`), whose unit `float()` would drop.
