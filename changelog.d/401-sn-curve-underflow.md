### S-N curves: very small stress ranges no longer raise ZeroDivisionError

- `calculations.sn_curve.sn_cycles_to_failure` works in log space when `stress_range ** m`
  underflows: it returns the closed-form life, or `inf` when that is beyond the largest double.
  It raised `ZeroDivisionError`, or lost digits just above the underflow. Other results are
  unchanged (#401).
