# Numeric input audit, 20 December 2026

The [reviewed findings](input-sweep-2026-12-20.csv) cover 942 probes of 97 functions and methods on assetutilities `566913f`. At the time of the audit, the fixes rejected 810 invalid inputs across 93 functions and methods. The other 132 calls retained their original results.

These examples show why the input checks happen before branching.

- Two risers of diameter 1 m at 1 m spacing have zero clearance. A minimum gap of −1 m or negative infinity changed the result from blocked to clear. Infinite spacing also passed.
- At reduced velocity 6, the Brooks screen flags vibration. NaN selected the no-vibration branch with zero amplitude.
- A NaN wall thickness could also select the elastic casing collapse regime.

## Method and limits

Run the [audit](../../scripts/audits/input_sweep.py) separately from CI with Python 3.12.

```sh
PYTHONPATH=src python3.12 scripts/audits/input_sweep.py > "$TMPDIR/findings.csv"
```

The script uses synthetic arguments for public numeric functions in calculations, constants, math helpers, line dynamics reports and unit adapters. It also exercises tracked quantities, arithmetic, configuration parsing and a decorated clearance comparison. It varies one scalar at a time, including nested bins, a casing record and temperature arrays edited after construction, empty histories and zero exposure. It excludes the two engineering decisions in #318 and #325. It does not execute file workflows, external tools or solvers.

The 143 baseline calls yielded 1,717 mutations using NaN, both infinities, a negative value and extra below-absolute-zero temperatures. The CSV omits existing `ValueError` refusals. Four rows record a former division by zero. Other rows show a returned value or a summary of the record. Baselines and observed outputs document previous behaviour. Regression tests use separate hand calculations.

Each `fixed` row raised `ValueError` after the audit fixes. Each `valid` row has a reason. The 130 signed cases include compression, pressure differences, offsets, receipts and workbook conventions. The audit allowed two non-finite exceptions, a NaN table query and positive infinite cycles to failure below a fatigue limit. Since then, `table_interp_1d` has changed to reject NaN queries with `ValueError`. A rerun emits the retained rows with status `open` for review. These probes sample the listed interfaces and branches.

## digitalmodel callers

No caller relying on the old behaviour was found. A read-only search of digitalmodel main at `7156e0b71fd80c1f36ace062ead37dd55689f623` checked Python imports, changed names and re-exports.

- `hydrodynamics/passing_ship/calculator.py` uses `TrackedQuantity` in `PassingShipCalculator.from_imperial` for dimensions, depth and density. It represents unlimited depth with `None` and bypasses conversion for that case. The benchmark report and its tests use finite values.
- `infrastructure/calculations/plate_buckling.py` uses `unit_checked` on the base factor and longitudinal, transverse and shear buckling stress methods. Those calls and their unit tests use finite dimensions and moduli.
- `infrastructure/utils/engineering_units.py` and its compatibility module re-export the unit API. Other matches were contract tests, unrelated constants or local definitions.

## Continual improvement

Include masked samples and mixed integer and floating-point grids in future input audits.
