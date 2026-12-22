"""Opt-in numeric audit. Run PYTHONPATH=src python scripts/audits/input_sweep.py > findings.csv.

Only call pure engineering functions with synthetic inputs. Review returned
values (including non-finite results) and unhandled arithmetic errors. The dated CSV adds
the review decisions to the baseline findings. Do not run this in CI.
"""
import copy
import csv
import dataclasses
import inspect
import math
import sys
from importlib import import_module
from pathlib import Path

import numpy as np

from assetutilities import math_helpers
from assetutilities.calculations import casing_pipe, sn_curve
from assetutilities.constants import conversions, seawater, seawater_mcp
from assetutilities.line_dynamics_report import bending_report as bending
from assetutilities.line_dynamics_report import layback_summary
from assetutilities.units import input_parser, unit_checked, unit_convert_mcp
from assetutilities.units.domains import energy, metocean
from assetutilities.units.quantity import TrackedQuantity


def cases():
    """Explicit modules avoid IO and CLI entry points. Fail loudly on a bad baseline."""
    row = bending.DynamicsRow("Hs1.00-Tp08.0", *([1.0] * 17))
    pipe = casing_pipe.CasingPipeProperties(10, 0.5, yield_strength_psi=80000)
    samples = {
        "pipe": pipe, "yield_strength_psi": 80000, "od_in": 10, "design_pressure_psi": 5000,
        "curve": sn_curve.SNCurve(100, 2, 1000, 3, 50), "environment": "air",
        "sea_states": [{"n_cycles": 1, "N_f": 10}], "blocks": [(1, 10)],
        "n": 2, "n_risers": 2, "pitch_diameter_ratio": 2, "nu": 0.3, "t": 0.1,
        "length": 5, "t_pretension": 5, "wt_m": 0.1, "kc_number": 1,
        "discount_rate": 0.1, "life_years": 2, "downtime_fraction": 0.1,
        "vr": 6.0, "x": 1.5, "x0": 1, "x1": 2, "xs": [1, 2, 3], "ys": [2, 4, 6],
        "raw": row, "raw_rows": (row, row), "metadata": bending.ReportMetadata("test_step", "", ""),
        "allowables": bending.ReportAllowables(2, 2, "1", 5),
        "inputs": layback_summary.LaybackSummaryInputs(*([(2, 1)] * 7)),
    }
    for key in ("segment_weights_lbf", "costs", "outputs", "annual_cycles",
                "stress_ranges", "cycle_counts", "kc_numbers"):
        samples[key] = [2, 1]
    payloads = {
        "casing_pipe_mcp": {"outside_diameter_in": 10, "wall_thickness_in": 0.5, "yield_strength_psi": 80000, "temperature_f": 70},
        "riser_viv_mcp": {"current_m_s": 1, "outside_diameter_m": 1, "natural_frequency_hz": 1, "strouhal_number": 0.2},
        "lifecycle_cost_mcp": {"costs": [1], "outputs": [1], "life_years": 2, "discount_rate": 0.1},
        "seawater_mcp": {"temperature_c": 10, "salinity_g_per_kg": 35},
        "unit_convert_mcp": {"value": 1, "from_unit": 'm', "to_unit": 'ft'},
    }
    modules = [conversions, seawater, seawater_mcp, math_helpers, bending,
               layback_summary, unit_convert_mcp]
    modules.extend(import_module(f"assetutilities.calculations.{p.stem}")
                   for p in sorted(Path(casing_pipe.__file__).parent.glob("[!_]*.py")))
    for module in modules:
        for name, fn in inspect.getmembers(module, inspect.isfunction):
            if fn.__module__ != module.__name__ and name not in getattr(module, "__all__", ()):
                continue
            if name.startswith("_") or name in {
                "crossflow_psd_amplitude",  # withdrawn (#318)
                "dnv_rp_c203_2011_d_curve", "excel_int_of_text",  # text only
            }:
                continue
            if name == "kim_natural_frequency_with_pressure":
                # #325: synthetic migration case. Reference force is 1 lbf.
                yield fn, dict(
                    fn_vacuum_hz=1.0, internal_pressure_psi=0.0,
                    external_pressure_psi=1.0, pipe_cross_section_in2=1.0,
                    riser_length_ft=2.0, riser_weight_lbf=math.pi**2,
                )
                continue
            if name == "mcp_tool":
                yield fn, {"payload": payloads[module.__name__.split(".")[-1]]}
                continue
            args = {k: samples.get(k, 1.0 if p.default is p.empty else p.default)
                    for k, p in inspect.signature(fn).parameters.items()}
            yield fn, args
            if name == "viv_wellhead_fatigue_damage":
                yield fn, dict(args, exposure_years=0)
            elif name in ("fatigue_damage_tdz", "wellhead_fatigue_accumulation"):
                yield fn, {k: [] if isinstance(v, list) else v for k, v in args.items()}
            elif name == "viv_fatigue_damage":
                yield fn, dict(args, stress_ranges=[0, 1], cycle_counts=[1, 0])
    for fn, units in ((energy.convert_energy_units, ("KWH", "MWH")),
                      (metocean.convert_speed, ("knots", "m/s")),
                      (metocean.convert_pressure, ("Pa", "hPa")),
                      (metocean.convert_length, ("feet", "m")),
                      (metocean.convert_temperature, ("kelvin", "celsius"))):
        yield fn, {"value": 1, "from_unit_str": units[0], "to_unit_str": units[1]}
    yield TrackedQuantity, {"value": 1, "unit": 'm'}
    yield TrackedQuantity, {"value": [2, 1], "unit": 'm'}
    quantity = TrackedQuantity(1, "")
    temperature = TrackedQuantity([0.0], "K")
    yield TrackedQuantity.__abs__, {"self": temperature}
    yield TrackedQuantity.__neg__, {"self": temperature}
    yield quantity.__lt__, {"other": 2}
    yield quantity.__truediv__, {"other": 2}
    yield quantity.__pow__, {"exponent": 2}
    yield input_parser.parse_config_value, {"value": 1, "field_name": 'diameter'}
    yield input_parser.parse_config_section, {"config_dict": {'diameter': 1, 'mass': 1, 'stress': 1}}
    yield input_parser.parse_config_section, {"config_dict": {"diameter": np.float32(2)}}

    @unit_checked(gap="m")
    def clearance(gap):
        return gap > 0

    yield clearance, {"gap": 1}


def leaves(obj, path=()):
    if isinstance(obj, TrackedQuantity):
        yield from leaves(obj.magnitude.tolist(), (*path, "value"))
        return
    if type(obj) in (float, int, np.float32):
        yield path, obj
        return
    if dataclasses.is_dataclass(obj):
        obj = vars(obj)
    if hasattr(obj, "_fields"):
        obj = obj._asdict()
    if isinstance(obj, (list, tuple, dict)):
        for key, value in (obj.items() if isinstance(obj, dict) else enumerate(obj)):
            yield from leaves(value, (*path, key))


def replace(obj, path, bad):
    """Change just one nested input, leaving the baseline intact."""
    if not path:
        return np.float32(bad) if isinstance(obj, np.float32) else bad
    key, *rest = path
    if isinstance(obj, TrackedQuantity):
        edited = TrackedQuantity(obj.magnitude.copy(), str(obj.units))
        edited.magnitude[tuple(rest)] = bad
        return edited
    if isinstance(obj, casing_pipe.CasingPipeProperties):
        # A caller can edit this mutable input after construction.
        pipe = copy.copy(obj)
        setattr(pipe, key, bad)
        return pipe
    if dataclasses.is_dataclass(obj) or hasattr(obj, "_fields"):
        change = {key: replace(getattr(obj, key), rest, bad)}
        return obj._replace(**change) if hasattr(obj, "_fields") else dataclasses.replace(obj, **change)
    item = replace(obj[key], rest, bad)
    if isinstance(obj, dict):
        return {**obj, key: item}
    return type(obj)([*obj[:key], item, *obj[key+1:]])


def describe(result):
    if isinstance(result, TrackedQuantity):
        return str(result.magnitude)
    if isinstance(result, dict):
        result = result.get("result", result)
        if "diameter" in result:
            return str([getattr(q, "magnitude", q) for q in result.values()])
        return describe(next(iter(result.values())))
    if dataclasses.is_dataclass(result):
        values = [v for _, v in leaves(result)]
        if isinstance(result, casing_pipe.CasingPipeRatings):
            return f"burst={result.burst_psi}, collapse={result.collapse_psi}, derating={result.derating_factor}"
        return type(result).__name__ + (" with non-finite fields" if not all(map(math.isfinite, values)) else "")
    return str(result)


def main():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["function", "input", "value", "behaviour before", "baseline", "status", "reason"])
    count = probes = 0
    for fn, args in cases():
        name = f"{fn.__module__}.{fn.__qualname__}"
        if fn.__name__ == "clearance":
            name = "assetutilities.units.computation.unit_checked"
        baseline = describe(fn(**args))
        count += 1
        for path, value in leaves(args):
            field = "".join(f"[{k}]" if isinstance(k, int) else "." + k for k in path).lstrip(".")
            bad_values = [math.nan, math.inf, -math.inf, -value if value > 0 else -1]
            if fn.__name__ == "kim_natural_frequency_with_pressure":
                if field in ("riser_length_ft", "riser_weight_lbf"):
                    bad_values.append(0.0)
                elif field == "internal_pressure_psi":
                    # 3 psi internal against 1 psi external gives a negative radicand.
                    bad_values.append(3.0)
            if field in ("celsius", "fahrenheit", "temperature_f"):
                bad_values.append(-500)
            for bad in bad_values:
                probes += 1
                try:
                    result = describe(fn(**replace(args, path, bad)))
                except ValueError:
                    continue
                except ArithmeticError as error:
                    result = type(error).__name__
                writer.writerow([name, field, bad, result, baseline, "open", ""])
    print(f"{count} baselines, {probes} probes", file=sys.stderr)


if __name__ == "__main__":
    main()
