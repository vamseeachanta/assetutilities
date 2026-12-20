# Direction and rounding, 20 December 2026

The [inventory](direction-rounding-2026-12-20.csv) records 162 functions and methods reviewed from assetutilities `6b2d6cb` and the corrections in #341. A row marked `fixed` includes callers whose behaviour changes through a corrected helper. The two deferred rows are #318 and #325.

## Scope

The review covers calculation branches, numerical helpers, unit and property limits, line dynamics summaries, missing-data decisions and the corresponding tool results. It includes use of minimum, maximum, integer conversion, ordering and presentation precision. File exporters, plot decorations and runtime metrics do not make calculation decisions. No calculation selects the nearest grade. Collapse factors are evaluated at the supplied strength.

## Findings and choices

- With 0.3 m diameter, 0.9 m spacing is exactly three diameters. The former binary product allowed this case to pass a strict test. Spacing, clear gap, reduced velocity and utilisation now use the round-trip decimal representation of the supplied numbers for arithmetic. An unequal result that converts to the exact limit is returned as the adjacent float on its own side. There is no tolerance band. This cannot recover precision already lost upstream.
- At the nominal stress knee, the second segment gives a log life 2/3000 below the first in both built-in environments. Increasing stress could extend life. The shorter life at the join now caps the high-stress branch until it drops below the cap. For a caller curve with the opposite mismatch, the second intercept is reduced to meet the first. This is a conservative numerical choice. The source rows are unchanged.
- The combined pipeline screen used to subtract external overpressure from the load ratio. A 1.1 axial ratio and a pressure contribution of −0.5 produced 0.6. The screen now refuses net external pressure because it cannot evaluate that collapse mode.
- At diameter divided by wall thickness of 10, the empirical collapse fit reverses direction between 300,000 and 400,000 psi. Collapse now shares the existing tool's 40,000–125,000 psi span. This restriction does not apply to independent burst or axial yield calculations. Derating stops at 400 °F. The explicitly defined ambient plateau remains.
- Outside a table the default is refusal. Explicit linear extrapolation produces a warning with the interval. Integration keeps the sign of a descending grid and rejects reversals. The discrete vibration screens retain their documented endpoint conventions.
- A column with 3,001 missing entries in 10,000 rows formerly passed as 30%. Integer counts now determine the verdict. Text and interactive reports show 30.01% and sort or plot the underlying fractions.

## Verification

The [regressions](../../tests/modules/calculations/test_direction_rounding.py) and [formula checks](../../tests/modules/calculations/test_formula_boundaries.py) use adjacent floats for strict decisions and small finite increments for slopes. They include dimensional scaling, reversed block order, both fatigue knees and all casing regime joins. [Interpolation](../../tests/test_math_helpers.py), [unit and workbook checks](../../tests/unit/test_numeric_boundaries.py), [tool ranges](../../tests/unit/test_tool_limits.py) and [validation reports](../../tests/unit/test_validation_counts.py) cover the other boundaries. Run `bash scripts/ci/fast_check.sh` with Python 3.12.

## digitalmodel callers

No caller with a changed result was found. The read-only search of digitalmodel main at `5d9e276385a4ba7e6d3833ea258a67a1b8dffc63` covered all 8,195 Python files, stubs and notebooks for changed names, module imports and re-exports. The VIV pilot mentions reduced velocity in descriptive text and imports the publication API. The structural configuration imports unchanged material constants.
