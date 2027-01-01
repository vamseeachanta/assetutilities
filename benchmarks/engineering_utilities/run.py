"""Run the engineering utilities benchmark (conversions, S-N curve, interpolation, integration).

Every case in ``cases.yaml`` goes through the public API of its module. The
script prints one line per case (PASS or FAIL, worst error against tolerance)
and a pass count.

Usage::

    python benchmarks/engineering_utilities/run.py [--cases PATH] [--id CASE_ID ...]

Exit status is 0 when the run completes, whatever the pass count: a failing
case is a finding to report, not a broken benchmark. ``--strict`` exits 1 when
any case fails. Invalid case files and unknown IDs exit 2.

Use YAML 1.2 with unique keys and no merge keys. Times such as 12:30:00
are text. Use trusted files only, as cases name Python callables to run.

* ``call``: ``"package.module:function"``.
* ``kwargs``: inputs. A value ``{new: "module:Callable", args, kwargs}`` calls a
  class or function and passes the result; ``{np: DTYPE, value: V}`` is a NumPy
  scalar of that dtype (``int64``, ``uint8``, ``float32``...); ``{array: [...]}``
  is a NumPy array, float unless ``dtype`` is given; ``{linspace: [start, stop,
  num]}`` is ``numpy.linspace`` and ``{sin_linspace: [...]}`` its sine.
  Both require finite real endpoints and a nonnegative Python or NumPy
  integer count. Floats and booleans are invalid counts.
* ``outputs``: output name -> path into the result. Path steps are separated
  by ``.``; a step is an attribute, a mapping key or an integer index. An
  empty path is the result itself.
* ``expected``: output name -> expected value (number, string, bool, null,
  ``.nan`` or ``.inf``). A NaN expected value passes only on NaN.
* ``raises``: the call must raise this exception class (by name, or a subclass
  of it); ``raises_match`` (a regular expression) then also requires its
  message to match. ``or_raises`` with ``expected``: that documented exception passes too;
  ``or_raises_match`` (a regular expression) then also requires its message to
  match, so an unrelated error of the same class does not pass.
* ``tolerance``: ``{rel: x}`` and/or ``{abs: x}`` with finite, non-negative
  real numbers. A mapping keyed by output name overrides the defaults.
* ``units``: unit of every kwarg and every expected output.
* ``renamed_from``: optional list of nonblank text IDs. Omit it or use ``[]``
  for no earlier IDs. A blank or null field makes the file invalid even
  when selecting another case. ``--id`` reports the new ID for a renamed case.

Warnings raised by the call (NumPy integer overflow, for example) are recorded
and printed with the case; they do not change the verdict.
"""

from __future__ import annotations

import argparse
import importlib
import math
import re
import sys
import warnings
from pathlib import Path
from typing import Any

import numpy as np
from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.events import DocumentStartEvent, ScalarEvent

from assetutilities.calculations._checks import require_finite, require_non_negative
from assetutilities.common._validation import _blank

HERE = Path(__file__).resolve().parent
DEFAULT_CASES = HERE / "cases.yaml"


# ---------------------------------------------------------------------------
# Resolution of the case description into calls
# ---------------------------------------------------------------------------
def _resolve(target: str) -> Any:
    module_name, _, attr = target.partition(":")
    if not attr:
        raise ValueError(f"target {target!r} must be 'module:name'")
    obj: Any = importlib.import_module(module_name)
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


def _build(value: Any) -> Any:
    """Resolve a trusted case input, recursively building lists and mappings.

    Grid specifications take [finite start, finite stop, nonnegative integer num].
    Literal inputs pass through so cases can exercise the target's own checks.
    """
    if isinstance(value, dict):
        if "new" in value:
            factory = _resolve(value["new"])
            return factory(*[_build(v) for v in value.get("args", [])],
                           **{k: _build(v) for k, v in value.get("kwargs", {}).items()})
        if "np" in value:
            return np.dtype(value["np"]).type(value["value"])
        if "array" in value:
            return np.asarray(value["array"], dtype=value.get("dtype", float))
        for kind in ("linspace", "sin_linspace"):
            if kind in value:
                start, stop, num = value[kind]
                start = require_finite(f"{kind}.start", start)
                stop = require_finite(f"{kind}.stop", stop)
                require_non_negative(f"{kind}.num", num)
                if not isinstance(num, (int, np.integer)):
                    raise ValueError(f"{kind}.num must be an integer, got {num!r}")
                grid = np.linspace(start, stop, num)
                return np.sin(grid) if kind == "sin_linspace" else grid
        return {k: _build(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_build(v) for v in value]
    return value


def _step(obj: Any, step: str) -> Any:
    if step.lstrip("-").isdigit() and isinstance(obj, (list, tuple, np.ndarray)):
        return obj[int(step)]
    if isinstance(obj, dict):
        return obj[step]
    return getattr(obj, step)


def _extract(result: Any, path: str) -> Any:
    value = result
    for step in path.split("."):
        if step:
            value = _step(value, step)
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.reshape(-1)[0]
    if isinstance(value, np.generic):
        value = value.item()
    return value


# ---------------------------------------------------------------------------
# Comparison and reporting
# ---------------------------------------------------------------------------
def _within(actual: Any, expected: Any, tol: dict) -> tuple[bool, float | None]:
    if isinstance(expected, bool):  # 0.0 == False in Python; demand a real Boolean
        return isinstance(actual, (bool, np.bool_)) and bool(actual) == expected, None
    if isinstance(expected, str) or expected is None:
        return actual == expected, None
    if actual is None or isinstance(actual, (str, bool)):
        return False, None
    actual = float(actual)
    if math.isnan(expected):
        return math.isnan(actual), None
    if math.isinf(expected):
        return actual == expected, None
    if not math.isfinite(actual):
        return False, math.inf
    error = actual - expected
    rel = abs(error) / abs(expected) if expected else (math.inf if error else 0.0)
    limit_ok = False
    if "abs" in tol and abs(error) <= tol["abs"]:
        limit_ok = True
    if "rel" in tol and rel <= tol["rel"]:
        limit_ok = True
    return limit_ok, rel


def _check_units(case: dict) -> None:
    units = case.get("units") or {}
    keys = set(case.get("expected") or {}) | set(case.get("kwargs", {}))
    missing = sorted(k for k in keys if k not in units)
    if missing:
        raise ValueError(f"units missing for {missing}")


def _no_numeric_strings(value: Any, where: str) -> None:
    """Refuse numbers written as text in inputs and expectations."""
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return
        if value.strip().lower() in ("nan", "inf", "-inf", "infinity"):
            return  # a unit or name, never written for a number here
        raise ValueError(f"{where}: {value!r} is a string; write numbers like 1.0e+8")
    if isinstance(value, dict):
        for key, item in value.items():
            _no_numeric_strings(item, f"{where}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _no_numeric_strings(item, f"{where}[{index}]")


def _raised_matches(exc: BaseException, name: str | None) -> bool:
    return bool(name) and any(cls.__name__ == name for cls in type(exc).__mro__)


def run_case(case: dict) -> dict:
    """Score a case mapping with units and either expected outputs or a refusal."""
    _check_units(case)
    if ("raises" in case) == ("expected" in case):
        raise ValueError(f"{case['id']}: give either expected or raises")
    if "expected" in case and not (isinstance(case["expected"], dict) and case["expected"]):
        raise ValueError(f"{case['id']}: expected must name at least one output")
    for key in ("kwargs", "expected"):
        _no_numeric_strings(case.get(key), key)
    # Validate every limit before the call, even if or_raises could pass.
    tolerance = case.get("tolerance", {"rel": 1e-9})
    if not isinstance(tolerance, dict):
        raise ValueError("tolerance must be a mapping")
    defaults = {}
    overrides = {}
    for key, limit in tolerance.items():
        if isinstance(limit, dict) and key in case.get("expected", {}):
            if not limit or not limit.keys() <= {"abs", "rel"}:
                raise ValueError(f"tolerance.{key} needs abs or rel")
            overrides[key] = {
                kind: require_non_negative(f"tolerance.{key}.{kind}", value)
                for kind, value in limit.items()
            }
        elif key in ("abs", "rel"):
            defaults[key] = require_non_negative(f"tolerance.{key}", limit)
        else:
            raise ValueError(f"invalid tolerance for {key!r}")
    func = _resolve(case["call"])
    kwargs = {k: _build(v) for k, v in case.get("kwargs", {}).items()}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = func(**kwargs)
        except Exception as exc:  # noqa: BLE001 - the exception is the outcome scored
            raised = exc
        else:
            raised = None
    notes = sorted({f"{w.category.__name__}: {w.message}" for w in caught})
    base = {"id": case["id"], "warnings": notes}

    if "raises" in case:
        pattern = case.get("raises_match")
        ok = (raised is not None and _raised_matches(raised, case["raises"])
              and (pattern is None or re.search(pattern, str(raised)) is not None))
        got = "no exception" if raised is None else f"{type(raised).__name__}: {raised}"
        want = case["raises"] if pattern is None else f"{case['raises']} matching {pattern!r}"
        row = {"output": "raises", "expected": want, "actual": got,
               "rel_error": None, "passes": ok}
        return {**base, "passes": ok, "rows": [row]}

    if raised is not None:
        pattern = case.get("or_raises_match")
        if _raised_matches(raised, case.get("or_raises")) and (
                pattern is None or re.search(pattern, str(raised))):
            row = {"output": "raises", "expected": case["or_raises"],
                   "actual": type(raised).__name__, "rel_error": None, "passes": True}
            return {**base, "passes": True, "rows": [row]}
        return {**base, "passes": False, "rows": [],
                "error": f"{type(raised).__name__}: {raised}"}

    paths = case.get("outputs", {})
    rows = []
    for name, expected in case["expected"].items():
        actual = _extract(result, paths.get(name, ""))
        ok, rel = _within(actual, expected, overrides.get(name, defaults))
        rows.append({"output": name, "expected": expected, "actual": actual,
                     "rel_error": rel, "passes": ok})
    return {**base, "passes": all(r["passes"] for r in rows), "rows": rows}


def load_cases(path: Path = DEFAULT_CASES) -> list[dict]:
    """Read a UTF-8 YAML 1.2 file from a Path with a nonblank filename.

    Cases need unique, nonblank text IDs. Earlier IDs must be a list of
    nonblank strings when supplied.
    """
    if not isinstance(path, Path) or _blank(path.name):
        raise ValueError("cases path must be a Path with a nonblank filename")
    text = path.read_text(encoding="utf-8")
    loader = YAML(typ="safe", pure=True)
    # YAML 1.1 resolves times as numbers. Merge keys bypass duplicate checks
    # in ruamel's safe constructor, so exclude both before construction.
    for event in loader.parse(text):
        if isinstance(event, DocumentStartEvent) and event.version not in (None, (1, 2)):
            raise ValueError("case files require YAML 1.2")
        if isinstance(event, ScalarEvent) and (
            event.tag == "tag:yaml.org,2002:merge" or (event.style is None and event.value == "<<")
        ):
            raise ValueError("YAML merges can hide duplicate keys")
    data = loader.load(text)
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError("expected a 'cases' list")
    cases = data["cases"]
    for index, case in enumerate(cases):
        if not isinstance(case, dict) or _blank(case.get("id")):
            raise ValueError(f"case {index} in {path} has no text id")
        previous = case.get("renamed_from", [])
        if not isinstance(previous, list) or any(map(_blank, previous)):
            raise ValueError(f"{case['id']}: renamed_from must be a list of nonblank text IDs")
    ids = [c["id"] for c in cases]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"duplicate case ids: {sorted(duplicates)}")
    return cases


def run(cases: list[dict]) -> list[dict]:
    results = []
    for case in cases:
        try:
            results.append(run_case(case))
        except Exception as exc:  # a broken case description is a failing case
            results.append({"id": case["id"], "passes": False, "rows": [], "warnings": [],
                            "error": f"{type(exc).__name__}: {exc}"})
    return results


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


def report(results: list[dict], out=sys.stdout) -> int:
    passed = sum(r["passes"] for r in results)
    for r in results:
        tag = "PASS" if r["passes"] else "FAIL"
        if "error" in r:
            print(f"{tag}  {r['id']}: {r['error']}", file=out)
        else:
            worst = max((row["rel_error"] or 0.0 for row in r["rows"]), default=0.0)
            print(f"{tag}  {r['id']}  max rel error {worst:.2e}", file=out)
            for row in r["rows"]:
                if not row["passes"]:
                    print(f"        {row['output']}: expected {_fmt(row['expected'])}, "
                          f"got {_fmt(row['actual'])}", file=out)
        for note in r.get("warnings", []):
            print(f"        warning {note}", file=out)
    print(f"\n{passed}/{len(results)} cases pass", file=out)
    return passed


def main(argv: list[str] | None = None) -> int:
    """Run the CLI with a list of argument strings or the process arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--id", action="append", help="run only these case ids")
    parser.add_argument("--strict", action="store_true", help="exit 1 if any case fails")
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError, YAMLError) as exc:
        parser.error(f"{args.cases}: {exc}")
    if args.id:
        known = {c["id"] for c in cases}
        renamed = {old: c["id"] for c in cases for old in c.get("renamed_from", [])}
        unknown = [i for i in dict.fromkeys(args.id) if i not in known]
        if unknown:
            parser.error("unknown case id(s): " + ", ".join(
                f"{i} (renamed to {renamed[i]})" if i in renamed else i for i in unknown))
        cases = [c for c in cases if c["id"] in set(args.id)]
    results = run(cases)
    passed = report(results)
    return 1 if args.strict and passed < len(results) else 0


if __name__ == "__main__":
    sys.exit(main())
