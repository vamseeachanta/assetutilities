### S-N curve input validation

- `calculations.sn_curve.sn_cycles_to_failure` now validates `stress_range` and `SNCurve`
  constants with `_checks.require_positive`, rejecting booleans, `None`, strings, and complex
  values with a `ValueError` naming the field while accepting NumPy and other `numbers.Real`
  scalars (#375).
