# Engineering Units Guide

How to use the `assetutilities.units` package for unit-safe engineering calculations with full provenance tracking.

## Quick Start

```python
from assetutilities.units import (
    get_registry,
    TrackedQuantity,
    CalculationAuditLog,
    UnitMismatchError,
    UnitSystemPolicy,
    unit_checked,
)

# Create a tracked quantity
pressure = TrackedQuantity(101.325, "kPa", source="atmospheric")
depth = TrackedQuantity(100.0, "m", source="site_survey")

# Convert units — provenance is recorded automatically
pressure_pa = pressure.to("Pa")
print(pressure_pa.magnitude)  # 101325.0
print(len(pressure_pa.provenance))  # 2 (created + converted)

# Arithmetic preserves tracking
force = pressure * TrackedQuantity(4.0, "m**2", source="deck_area")
print(force.to("kN").magnitude)  # 405.3 kN
```

## Core Components

### Unit Registry

The singleton registry includes standard SI/Imperial units plus custom energy and offshore units.

```python
from assetutilities.units import get_registry

ureg = get_registry()

# Standard units
q = ureg.Quantity(100, "m")

# Custom energy units (BOE, MCF, MMBTU, etc.)
energy = ureg.Quantity(1, "BOE")
print(energy.to("MMBTU"))  # 5.8 MMBTU
```

The gas units (`MCF`, `SCF`, `MMCF`, `BCF`, `TCF`) are energy equivalents, not volumes, so they do not
convert to `m**3`. The registry assumes a gross heat content of 1,036 Btu per cubic foot
(US EIA, Monthly Energy Review, September 2026, Table A4, 2025 preliminary). The factor is
`assetutilities.units.registry.GAS_HEAT_CONTENT_BTU_PER_CF`. For gas of a known heat content, multiply
the volume by that heat content instead.

### TrackedQuantity

Wraps `pint.Quantity` with provenance tracking. Every creation, conversion, and arithmetic operation is recorded.

```python
from assetutilities.units import TrackedQuantity

# Create with source label
thickness = TrackedQuantity(25.0, "mm", source="drawing_rev3")

# Convert (records provenance)
thickness_m = thickness.to("m")
print(thickness_m.magnitude)  # 0.025

# Arithmetic (merges provenance from both operands)
length = TrackedQuantity(10.0, "m", source="field_measurement")
area = thickness_m * length

# Inspect provenance
for entry in area.provenance:
    print(f"  {entry.operation}: {entry.source} → {entry.to_unit}")

# Serialize for storage
data = area.to_dict()
restored = TrackedQuantity.from_dict(data)
```

Use finite real scalars or rectangular arrays of readings with a Pint unit.
Empty numeric arrays are valid. Remove missing or masked observations before
construction. Boolean flags, dates, durations, complex numbers and text are
invalid magnitudes. Absolute temperatures must be at or above zero kelvin.

Numbers, NumPy arrays and pint quantities can stand on either side of `+`, `-`, `*` and `/`.
Unary minus, `abs()`, `**` and `sum()` work too. Each one adds a step to the history.

```python
diameter = 2 * TrackedQuantity(0.25, "m", source="drawing_rev3")
gap = TrackedQuantity(0.1, "m") - diameter
print(abs(gap).magnitude)  # 0.4
```

Comparisons use the value with its unit and leave the history out:

```python
TrackedQuantity(1.0, "m") == TrackedQuantity(100.0, "cm")  # True
TrackedQuantity(1.0, "m") == TrackedQuantity(1.0, "s")     # False
TrackedQuantity(1.0, "m") < TrackedQuantity(1.0, "s")      # raises UnitMismatchError
```

- Temperature equality allows an absolute difference of `1e-12` K to account for rounding during conversion. Tracked quantities widen float16 and float32 Pint readings before checking absolute zero and converting to kelvin. Other quantities use Pint equality.
- Array comparisons use NumPy broadcasting. A temperature reading and a temperature interval compare unequal at every position.
- A tracked quantity has no hash, so it cannot be a dictionary key or a member of a set.

Subtracting two temperatures produces a signed interval. The shared registry
preserves intervals when converting between kelvin, millikelvin, Rankine,
Celsius and Fahrenheit. Subtracting an interval from a reading gives another
absolute temperature.

Use kelvin when scaling an absolute reading. Convert Celsius or Fahrenheit
readings to kelvin first because those scales have offsets. The same nonzero
interval expressed in two units gives a ratio of one. You can calculate that
ratio first or multiply and divide in either order. The result is still an
absolute reading and cannot fall below zero kelvin. This also holds for a
ratio of energies when the heat calculation uses a temperature interval.

In compound products you may see `reading_kelvin` in the audit trail. It has
the same scale as kelvin and keeps the absolute reading separate from the K in
a heat capacity. Keep the tracked product when dividing heat by capacity to
recover a signed interval. Converting the intermediate heat to plain joules
discards the interval units.

```python
base = TrackedQuantity(290, "K")
drop = TrackedQuantity(300, "K") - base
print(drop.to("mK").magnitude)  # 10000.0
print((base - drop.to("degR")).to("degC").magnitude)  # about 6.85
converted = drop.to("mK")
gain = drop / converted
for adjusted in (base * gain, base * drop / converted, base / converted * drop):
    reading = adjusted.to("degC")
    print(reading.magnitude)  # about 16.85
    print(reading.magnitude >= 20)  # False

# Assume a specific heat of 4186 J/(kg K) for this example.
mass = TrackedQuantity(2, "kg")
cp = TrackedQuantity(4186, "J/(kg*K)")
heat = mass * cp * drop
reference = TrackedQuantity(83720, "J")  # 2 * 4186 * 10
gain = heat / reference
print((base * gain).to("degC").magnitude)  # about 16.85
adjusted = base * mass * cp * drop / reference
print(adjusted.to("degC").magnitude)  # about 16.85, below 20

capacity = mass * cp  # 8372 J/K
start = TrackedQuantity(20, "degC")
recovered = heat / capacity  # 83720 J / (8372 J/K) gives a 10 K interval
print((start - recovered).to("degC").magnitude)  # 10.0
print((start - (-heat / capacity)).to("degC").magnitude)  # 30.0
```

### @unit_checked Decorator

Declare a unit for every tracked argument except unitless ratios. Angles
require a declaration such as `angle="degree"` or `angle="radian"`.
Without a declaration, tracked percentages become plain ratios and raw
arguments pass through unchanged.

Tracked and declared magnitudes must be finite, unmasked real scalars, sequences
or arrays. Absolute temperatures must be at least zero kelvin. The decorator
checks raw magnitudes in the declared unit and passes them through unchanged.

```python
from assetutilities.units import TrackedQuantity, unit_checked

@unit_checked(force="N", area="m**2", _return="Pa")
def calc_stress(force, area):
    return force / area

# With TrackedQuantity — converts and wraps result
f = TrackedQuantity(500.0, "kN", source="load_case_1")
a = TrackedQuantity(2.0, "m**2", source="section_props")
stress = calc_stress(f, a)
print(stress)  # TrackedQuantity(250000.0, 'pascal', provenance=...)

# With raw floats — backward compatible
stress_raw = calc_stress(500000.0, 2.0)
print(stress_raw)  # 250000.0 (plain float)
```

## Input Parsing

Parse config files (YAML/JSON) into tracked quantities with automatic unit inference.

```python
from assetutilities.units.input_parser import parse_config_section

config = {
    "water_depth": 120.0,
    "wave_height": 3.5,
    "temperature": 15.0,
    "analysis_name": "storm_case_1",  # non-numeric, passes through
}

parsed = parse_config_section(config, unit_system="SI", source="config.yml")
print(parsed["water_depth"])  # TrackedQuantity(120.0, 'meter', ...)
print(parsed["analysis_name"])  # "storm_case_1" (unchanged)
```

### Unit Systems

Three built-in unit systems for field name inference:

| System | Length | Stress | Force | Temperature |
|--------|--------|--------|-------|-------------|
| `SI` | m | Pa | N | degC |
| `inch` | inch | psi | lbf | degF |
| `metric_engineering` | mm | MPa | kN | degC |

## Error Handling

### UnitMismatchError

Engineering-friendly exception for dimension mismatches. Replaces raw pint errors with clear context.

```python
from assetutilities.units import TrackedQuantity, UnitMismatchError

pressure = TrackedQuantity(100.0, "Pa", source="gauge")
length = TrackedQuantity(5.0, "m", source="tape")

try:
    result = pressure + length
except UnitMismatchError as e:
    print(e)
    # "Cannot add 'pascal' and 'meter': incompatible dimensions"
    print(e.original_error)  # underlying pint.DimensionalityError
```

### UnitSystemPolicy

Enforce a consistent unit system across a project.

```python
from assetutilities.units import TrackedQuantity, UnitSystemPolicy

# Auto-convert mode (default)
policy = UnitSystemPolicy(system="SI", auto_convert=True)
thickness_mm = TrackedQuantity(25.0, "mm", source="drawing")
thickness_si = policy.enforce(thickness_mm, "length")
print(thickness_si)  # 0.025 m (converted, provenance recorded)

# Strict mode — raises on wrong units
strict_policy = UnitSystemPolicy(system="SI", strict=True, auto_convert=False)
try:
    strict_policy.enforce(thickness_mm, "length")
except ValueError as e:
    print(e)  # "Unit policy violation: expected 'm' for 'length', got 'millimeter'"

# Validate without converting
print(policy.validate(thickness_mm, "length"))  # False (mm ≠ m)
```

## Audit Trail

### CalculationAuditLog

Aggregate provenance across an entire calculation for engineering audits.

```python
from assetutilities.units import TrackedQuantity, CalculationAuditLog

audit = CalculationAuditLog()

# Record inputs
E = TrackedQuantity(210e9, "Pa", source="material_cert")
t = TrackedQuantity(0.025, "m", source="drawing")
audit.add_input("E", E)
audit.add_input("t", t)

# Record computation steps
audit.add_step("Calculate buckling stress: sigma_cr = k * E * (t/D)^2")

# Record outputs
sigma_cr = TrackedQuantity(145.8e6, "Pa", source="calculated")
audit.add_output("sigma_cr", sigma_cr)

# Human-readable summary
print(audit.summary())

# JSON export
print(audit.to_json())

# CSV export
print(audit.to_csv())

# Filter by unit
meter_inputs = audit.filter_inputs(unit="m")
print(meter_inputs)  # {"t": TrackedQuantity(0.025, "m", ...)}
```

## Lineage Visualization

Build a directed graph of quantity lineage from an audit log.

```python
from assetutilities.units.visualization import LineageGraph

graph = LineageGraph.from_audit_log(audit)

# Inspect nodes and edges
for node in graph.nodes:
    print(f"  {node['role']}: {node['name']} = {node['value']} {node['unit']}")

for edge in graph.edges:
    print(f"  {edge['source']} → {edge['target']}: {edge['operation']}")

# Export to Graphviz DOT format
dot_str = graph.to_dot()
# Save to file and render: dot -Tsvg lineage.dot -o lineage.svg

# Export to dict for JSON serialization
data = graph.to_dict()
```

## Output Formatting

### FormatTemplate

Control per-quantity-type formatting (precision, scientific notation, suffixes).

```python
from assetutilities.units.output_formatter import FormatTemplate, UnitFormatter

formatter = UnitFormatter()

# One-off template
pressure = TrackedQuantity(101325.0, "Pa", source="calc")
tmpl = FormatTemplate(precision=2, notation="scientific", suffix=" (abs)")
print(formatter.format_quantity(pressure, template=tmpl))
# "1.01e+05 pascal (abs)"

# Register templates for auto-resolution
formatter.register_template("pressure", FormatTemplate(precision=1))
formatter.register_template("length", FormatTemplate(precision=3))

length = TrackedQuantity(12.3456, "m", source="survey")
print(formatter.format_quantity(length))  # "12.346 meter"
```

## Adding Custom Units

Register domain-specific units in the singleton registry.

```python
from assetutilities.units import get_registry

ureg = get_registry()

# Define a custom unit
ureg.define("barrel_per_day = barrel / day = bpd")

q = ureg.Quantity(1000, "bpd")
print(q.to("m**3 / s"))
```
