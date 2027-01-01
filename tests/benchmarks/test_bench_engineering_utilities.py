"""Engineering utilities benchmark: every case in benchmarks/engineering_utilities/cases.yaml.

Each case runs through the public API (benchmarks/engineering_utilities/run.py)
and is compared with a published value (NIST SP 811, NIST Handbook 44,
DNV-RP-C203, EIA, Eurostat) or an independent closed-form calculation shown in
the case. A case that disagrees is a finding with an open issue; it is marked
xfail (strict) in KNOWN_GAPS until the module is fixed, so a fix shows up as XPASS.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "benchmarks" / "engineering_utilities" / "run.py"

_spec = importlib.util.spec_from_file_location("bench_engineering_utilities_run", RUNNER)
run = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = run
_spec.loader.exec_module(run)

CASES = run.load_cases()

# Case id -> issue for a known discrepancy (do not change the module here).
# Empty: the four defects found by this benchmark were fixed on main
# (#398 by #403, #399, #400 and #401 closed 24 Dec 2026), so all cases pass.
KNOWN_GAPS: dict[str, str] = {}

SOURCE_TYPES = {"standard", "published_table", "hand_calculation"}

# Topics the benchmark must keep covering (case id prefix -> minimum count).
TOPICS = {"conv-": 20, "meto-": 8, "energy-": 6, "mcp-": 10, "sn-": 12,
          "interp-": 12, "integ-": 6, "pipe-": 4}

UNUSUAL = ("nan", "zero", "numpy", "none", "refused", "underflow", "absolute-zero")


def _param(case):
    marks = []
    if case["id"] in KNOWN_GAPS:
        marks.append(pytest.mark.xfail(reason=KNOWN_GAPS[case["id"]], strict=True))
    return pytest.param(case, id=case["id"], marks=marks)


@pytest.mark.parametrize("case", [_param(c) for c in CASES])
def test_case_matches_reference(case):
    result = run.run_case(case)
    failures = [
        f"{row['output']}: expected {row['expected']!r}, got {row['actual']!r}"
        for row in result["rows"] if not row["passes"]
    ]
    assert result["passes"], "; ".join(failures) or result.get("error", "")


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case_is_documented(case):
    source = case["source"]
    assert source["type"] in SOURCE_TYPES
    assert source["ref"].strip()
    if source.get("assumed"):
        assert source.get("reason", "").strip(), "say why the value is assumed"
    else:
        assert source.get("confirmed_by", "").strip(), "name a second source or mark assumed"
    assert case.get("hand_calculation", "").strip(), "show the arithmetic"
    assert case["function"].count(":") == 1
    assert ("expected" in case) != ("raises" in case)
    run._check_units(case)  # every input and output carries a unit


def test_case_count_in_range():
    assert 40 <= len(CASES) <= 100


def test_topics_are_covered():
    for prefix, minimum in TOPICS.items():
        count = sum(c["id"].startswith(prefix) for c in CASES)
        assert count >= minimum, f"{prefix}: {count} cases, want {minimum}"


def test_unusual_inputs_are_covered():
    """NaN, zero, NumPy integer types and refusals are scored, not only typical values."""
    for word in ("nan", "zero", "numpy"):
        assert sum(word in c["id"] for c in CASES) >= 3, word
    assert sum(any(w in c["id"] for w in UNUSUAL) for c in CASES) >= 30


def test_known_gaps_name_existing_cases():
    ids = {c["id"] for c in CASES}
    assert set(KNOWN_GAPS) <= ids


def test_runner_prints_pass_count():
    out = io.StringIO()
    results = run.run(CASES)
    passed = run.report(results, out=out)
    assert f"{passed}/{len(CASES)} cases pass" in out.getvalue()
    assert passed == len(CASES) - len(KNOWN_GAPS)


# The runner itself: a raises case fails when nothing (or the wrong error) is raised,
# a NaN expectation passes only on NaN, and or_raises admits only the named error.
_POSITIVE = "assetutilities.calculations._checks:require_positive"
_TABLE = "assetutilities.math_helpers:table_interp_1d"


def _case(**fields):
    base = {"id": "self-test", "function": _POSITIVE, "call": _POSITIVE, "source": {},
            "units": {"name": "-", "value": "-", "x": "-", "xs": "-", "ys": "-", "y": "-"}}
    return {**base, **fields}


def test_runner_raises_case_needs_the_named_exception():
    refused = {"name": "s", "value": -1.0}
    assert run.run_case(_case(kwargs=refused, raises="ValueError"))["passes"]
    assert not run.run_case(_case(kwargs={"name": "s", "value": 4.0}, raises="ValueError"))["passes"]
    assert not run.run_case(_case(kwargs=refused, raises="TypeError"))["passes"]


def test_runner_nan_expectation_passes_only_on_nan():
    # table_interp_1d now refuses a NaN query (#447), so a stand-in returns the value.
    from unittest.mock import patch

    target = "assetutilities.math_helpers.table_interp_1d"
    nan_case = _case(call=_TABLE, kwargs={"x": 0.5, "xs": [0.0, 1.0], "ys": [0.0, 1.0]},
                     expected={"y": float("nan")})
    with patch(target, return_value=float("nan")):
        assert run.run_case(nan_case)["passes"]
    for value in (0.5, float("inf"), 0.0):
        with patch(target, return_value=value):
            assert not run.run_case(nan_case)["passes"]


def test_runner_or_raises_admits_only_the_named_error():
    case = _case(kwargs={"name": "s", "value": -1.0}, expected={"y": 1.0}, or_raises="ValueError")
    assert run.run_case(case)["passes"]
    assert not run.run_case({**case, "or_raises": "TypeError"})["passes"]


def test_runner_builds_numpy_scalars_and_arrays():
    import numpy as np

    scalar = run._build({"np": "int8", "value": -100})
    assert isinstance(scalar, np.int8) and scalar == -100
    array = run._build({"array": [1, 2], "dtype": "uint16"})
    assert array.dtype == np.uint16
    assert run._build({"array": [1, 2]}).dtype == np.float64


def test_runner_or_raises_match_needs_the_message():
    case = _case(kwargs={"name": "s", "value": -1.0}, expected={"y": 1.0},
                 or_raises="ValueError", or_raises_match="must be positive")
    assert run.run_case(case)["passes"]
    assert not run.run_case({**case, "or_raises_match": "overflow"})["passes"]


# Review round 2: controlled false answers must fail their cases.
_BY_ID = {c["id"]: c for c in CASES}


def test_tiny_stress_case_rejects_an_unrelated_refusal():
    from unittest.mock import patch

    case = _BY_ID["sn-tiny-stress-underflow"]
    target = "assetutilities.calculations.sn_curve.sn_cycles_to_failure"
    with patch(target, side_effect=ValueError("unrelated")):
        assert not run.run_case(case)["passes"]
    with patch(target, side_effect=ValueError("stress_range must be positive, got -1")):
        assert not run.run_case(case)["passes"]
    with patch(target, side_effect=ValueError("stress_range 1e-120: life overflows")):
        assert run.run_case(case)["passes"]
    with patch(target, return_value=float("inf")):
        assert run.run_case(case)["passes"]
    with patch(target, return_value=float("nan")):
        assert not run.run_case(case)["passes"]
    with patch(target, side_effect=ValueError("")):  # no message at all
        assert not run.run_case(case)["passes"]


def test_inhg_case_rejects_the_next_rounded_value():
    from unittest.mock import patch

    case = _BY_ID["meto-pressure-inhg-to-pa"]
    target = "assetutilities.units.domains.metocean.convert_pressure"
    # 3386.389505 rounds to 3386.390, not the printed 3386.389.
    with patch(target, return_value=3386.389505):
        assert not run.run_case(case)["passes"]
    with patch(target, return_value=3386.388640341):  # the module's real result
        assert run.run_case(case)["passes"]
    with patch(target, return_value=float("nan")):
        assert not run.run_case(case)["passes"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_metre_arguments_are_labelled_in_metres(case):
    """An argument named *_m takes metres; the case must not relabel it."""
    units = case.get("units") or {}
    for name in case.get("kwargs", {}):
        if name.endswith("_m"):
            assert units.get(name) == "m", f"{name} is in metres, labelled {units.get(name)!r}"


# Review round 3: messages about another field, refusals that do not name the
# argument, and unknown --id selections must not pass.
_SN = "assetutilities.calculations.sn_curve.sn_cycles_to_failure"


@pytest.mark.parametrize("message", [
    "max_stress_range out of range",            # another field, not the #401 argument
    "stress_range is valid, m1 out of range",   # the reason belongs to m1
    "stress_range must be positive, got 1e-120",
    "curve.stress_range overflow",
    "",
])
def test_tiny_stress_case_rejects_errors_about_another_field(message):
    from unittest.mock import patch

    with patch(_SN, side_effect=ValueError(message)):
        assert not run.run_case(_BY_ID["sn-tiny-stress-underflow"])["passes"]


@pytest.mark.parametrize("message", [
    "stress_range 1e-120: life overflows",
    "stress_range out of range",
    "stress_range too small: S**m underflows to 0.0",
    "stress_range=1e-120: computed life overflows",
    "stress_range is too small",
])
def test_tiny_stress_case_accepts_a_range_error_on_stress_range(message):
    from unittest.mock import patch

    with patch(_SN, side_effect=ValueError(message)):
        assert run.run_case(_BY_ID["sn-tiny-stress-underflow"])["passes"]


@pytest.mark.parametrize("message,passes", [
    ("temperature out of range", False),
    ("", False),
    ("max_psi must be a number", False),
    ("psi must be a finite number, got None", True),
])
def test_missing_pressure_refusal_must_name_psi(message, passes):
    from unittest.mock import patch

    target = "assetutilities.constants.conversions.psi_to_mpa"
    with patch(target, side_effect=ValueError(message)):
        assert run.run_case(_BY_ID["conv-psi-none-refused"])["passes"] is passes


def test_runner_raises_match_needs_the_message():
    refused = _case(kwargs={"name": "s", "value": -1.0}, raises="ValueError")
    assert run.run_case({**refused, "raises_match": "must be positive"})["passes"]
    assert not run.run_case({**refused, "raises_match": "overflow"})["passes"]


@pytest.mark.parametrize("ids", [
    ["pipe-inertia-numpy-int32-millimetres"],
    ["conv-ft-to-m-zero", "pipe-inertia-numpy-int32-millimetres"],
])
def test_strict_run_rejects_unknown_case_ids(ids, capsys):
    argv = ["--strict"] + [a for i in ids for a in ("--id", i)]
    with pytest.raises(SystemExit) as stop:
        run.main(argv)
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "pipe-inertia-numpy-int32-millimetres" in err
    assert "pipe-inertia-numpy-int32-synthetic-metres" in err  # the rename is named


def test_strict_run_of_a_failing_case_exits_1():
    from unittest.mock import patch

    pipe = "pipe-inertia-numpy-int32-synthetic-metres"
    target = "assetutilities.math_helpers.pipe_moment_of_inertia"
    with patch(target, return_value=1.0):  # a wrong answer must fail strict mode
        assert run.main(["--strict", "--id", pipe]) == 1
    assert run.main(["--strict", "--id", pipe]) == 0
    assert run.main(["--strict", "--id", "conv-ft-to-m-zero"]) == 0


def test_renamed_nan_case_id_names_the_new_id(capsys):
    with pytest.raises(SystemExit) as stop:
        run.main(["--strict", "--id", "interp-table-nan-gives-nan"])
    assert stop.value.code == 2
    assert "interp-table-nan-refused" in capsys.readouterr().err


@pytest.mark.parametrize("previous", [
    "", "null", "old", "{}", "[old, null]", "[true]", "[42]", "[.nan]",
    "[2026-01-01]", "['  ']", "[[old]]",
])
def test_invalid_renamed_from_stops_selection_of_another_case(tmp_path, previous, capsys):
    path = tmp_path / "rename.yaml"
    path.write_text(f"""cases:
- id: other
  renamed_from: {previous}
- id: probe
  call: assetutilities.constants.conversions:ft_to_m
  kwargs: {{ft: 0}}
  units: {{ft: ft, length: m}}
  expected: {{length: 0}}
""", encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        run.main(["--strict", "--cases", str(path), "--id", "probe"])
    assert stop.value.code == 2
    error = capsys.readouterr().err
    assert "other" in error and "renamed_from" in error


def test_load_cases_requires_a_path_with_a_file_name():
    import datetime

    import numpy as np

    for invalid in (None, True, np.bool_(False), np.ma.masked, np.nan, np.int32(1),
                    np.timedelta64(1, "ns"), np.datetime64("2026-01-01"),
                    datetime.timedelta(days=1), datetime.datetime(2026, 1, 1),
                    1 + 0j, "bad", Path("  ")):
        with pytest.raises(ValueError, match="path"):
            run.load_cases(invalid)


_FT = {"id": "probe", "call": "assetutilities.constants.conversions:ft_to_m",
       "units": {"ft": "ft", "length": "m"}}


def _write_cases(tmp_path, cases):
    import yaml

    path = tmp_path / "probe.yaml"
    path.write_text(yaml.safe_dump({"cases": cases}), encoding="utf-8")
    return path


@pytest.mark.parametrize("count", [0.3 / 0.1 + 1, 3.9])
def test_strict_run_does_not_truncate_an_unpaired_simpson_grid(tmp_path, count):
    # Linear force from 0 to 3 N over 0.3 m gives 3 * 0.3 / 2 = 0.45 J.
    # Four samples leave one interval unpaired. Truncating to three hides it.
    for num, status in [(3, 0), (4, 1), (count, 1)]:
        case = {"id": "work", "call": "assetutilities.math_helpers:simpsons",
                "kwargs": {"xs": {"linspace": [0, 0.3, num]},
                           "ys": {"linspace": [0, 3, num]}},
                "units": {"xs": "m", "ys": "N", "work": "J"},
                "expected": {"work": 0.45}}
        path = _write_cases(tmp_path, [case])
        assert run.main(["--strict", "--cases", str(path)]) == status


@pytest.mark.parametrize("kind", ["linspace", "sin_linspace"])
def test_strict_run_cannot_score_a_boolean_count_as_a_simpson_refusal(tmp_path, kind):
    case = {"id": "short", "call": "assetutilities.math_helpers:simpsons",
            "kwargs": {"xs": {kind: [0, 1, True]}, "ys": [0]},
            "units": {"xs": "-", "ys": "-"}, "raises": "ValueError"}
    path = _write_cases(tmp_path, [case])
    assert run.main(["--strict", "--cases", str(path)]) == 1


@pytest.mark.parametrize("kind", ["linspace", "sin_linspace"])
def test_grid_requires_finite_endpoints_and_an_integer_count(kind):
    import datetime

    import numpy as np

    grid = [np.int32(0), np.float64(np.pi), np.int32(3)]
    expected = [0, np.pi / 2, np.pi] if kind == "linspace" else [0, 1, 0]
    np.testing.assert_allclose(run._build({kind: grid}), expected, atol=1e-15)
    assert run._build({kind: [0, 1, 0]}).size == 0
    for count in (3.9, 3.0, -1):
        with pytest.raises(ValueError, match="num"):
            run._build({kind: [0, 1, count]})
    for index, field in enumerate(("start", "stop", "num")):
        for invalid in (True, False, np.bool_(True), np.ma.masked, np.nan, np.inf, None,
                        np.timedelta64(3, "ns"), np.datetime64("2026-01-01"),
                        datetime.timedelta(days=3), datetime.datetime(2026, 1, 1),
                        3 + 0j, np.complex128(3), "bad", "3"):
            args = grid.copy()
            args[index] = invalid
            with pytest.raises(ValueError, match=field):
                run._build({kind: args})


@pytest.mark.parametrize("ft", [0, 1, 1000])
@pytest.mark.parametrize("expected", [{}, [], None])
def test_strict_run_fails_a_case_with_no_expected_output(tmp_path, ft, expected):
    path = _write_cases(tmp_path, [{**_FT, "kwargs": {"ft": ft}, "expected": expected}])
    assert run.main(["--strict", "--cases", str(path)]) == 1


@pytest.mark.parametrize("actual", [0.0, 0, 1.0, 1, None, "False"])
@pytest.mark.parametrize("expected", [False, True])
def test_boolean_expectation_needs_a_boolean_result(actual, expected):
    assert run._within(actual, expected, {}) == (False, None)


def test_boolean_expectation_accepts_python_and_numpy_booleans():
    import numpy as np

    for value in (False, np.bool_(False)):
        assert run._within(value, False, {}) == (True, None)
        assert run._within(value, True, {}) == (False, None)


def test_strict_run_fails_a_number_scored_against_false(tmp_path):
    path = _write_cases(tmp_path, [{**_FT, "kwargs": {"ft": 0}, "expected": {"length": False}}])
    assert run.main(["--strict", "--cases", str(path)]) == 1
    path = _write_cases(tmp_path, [{**_FT, "kwargs": {"ft": 0}, "expected": {"length": 0.0}}])
    assert run.main(["--strict", "--cases", str(path)]) == 0


@pytest.mark.parametrize("bad", [{"call": "x:y"}, {"id": ""}, {"id": "  "}, {"id": 3}, "text", None])
def test_a_case_without_a_text_id_is_named_in_the_error(tmp_path, bad):
    path = _write_cases(tmp_path, [bad])
    with pytest.raises(ValueError, match="case 0 .* has no text id"):
        run.load_cases(path)


@pytest.mark.parametrize("message, passes", [
    ("x must be finite, got nan", True),
    ("x is valid, ys must be finite", False),
    ("x must be infinite", False),
    ("xs must be finite, got nan", False),
])
def test_nan_query_refusal_must_name_x_as_not_finite(message, passes):
    import re

    case = next(c for c in CASES if c["id"] == "interp-table-nan-refused")
    assert (re.search(case["raises_match"], message) is not None) is passes


@pytest.mark.parametrize("tolerance, expected", [
    ({"rel": True}, 100),
    ({"abs": True}, 1),
    ({"length": {"rel": True}}, 100),
    ({"length": {"abs": True}}, 1),
    ({"rel": False, "abs": 1}, 1),
])
def test_strict_run_rejects_boolean_tolerances(tmp_path, tolerance, expected):
    case = {**_FT, "kwargs": {"ft": 1}, "expected": {"length": expected},
            "tolerance": tolerance}
    path = _write_cases(tmp_path, [case])
    assert run.main(["--strict", "--cases", str(path)]) == 1


@pytest.mark.parametrize("kind", ["abs", "rel"])
def test_tolerances_require_finite_non_negative_reals(kind):
    import datetime

    import numpy as np

    case = {**_FT, "kwargs": {"ft": np.int32(1)}, "expected": {"length": 0.3048}}
    for invalid in (True, False, np.bool_(True), np.ma.masked, np.nan, np.inf, None,
                    np.timedelta64(1, "ns"), np.datetime64("2020-01-01"),
                    datetime.timedelta(days=1), datetime.datetime(2020, 1, 1),
                    1 + 0j, "bad", "1", -1):
        with pytest.raises(ValueError, match=f"tolerance.*{kind}"):
            run.run_case({**case, "tolerance": {kind: invalid}})
    assert run.run_case({**case, "tolerance": {kind: np.int32(0)}})["passes"]


@pytest.mark.parametrize("document", [
    "cases: [{id: wrong}]\ncases: [{id: correct}]",
    "cases: [{id: probe, expected: {length: 100}, expected: {length: 0.3048}}]",
    "cases: [{id: probe, expected: {length: 100, 'length': 0.3048}}]",
    "cases: [{id: probe, tolerance: {abs: 0, abs: 1}}]",
    "cases: [{id: probe, <<: {}, expected: {x: 1}, expected: {x: 2}}]",
])
def test_duplicate_keys_stop_loading_before_scoring(tmp_path, document, capsys):
    path = tmp_path / "probe.yaml"
    path.write_text(document, encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        run.main(["--strict", "--cases", str(path)])
    assert stop.value.code == 2
    assert "duplicate" in capsys.readouterr().err.lower()


@pytest.mark.parametrize("time", ["12:30:00", "12:30:00.5"])
def test_unquoted_time_is_text_and_fails_as_a_length(tmp_path, time):
    path = tmp_path / "clock.yaml"
    path.write_text(f"""cases:
- id: clock
  call: assetutilities.constants.conversions:ft_to_m
  kwargs: {{ft: {time}}}
  units: {{ft: ft, length: m}}
  expected: {{length: 13716}}
""", encoding="utf-8")
    assert run.load_cases(path)[0]["kwargs"]["ft"] == time
    assert run.main(["--strict", "--cases", str(path)]) == 1


def test_yaml_11_cannot_restore_sexagesimal_numbers(tmp_path):
    path = tmp_path / "legacy.yaml"
    path.write_text("%YAML 1.1\n---\ncases: [{id: clock, kwargs: {ft: 12:30:00}}]",
                    encoding="utf-8")
    with pytest.raises(ValueError, match="YAML 1.2"):
        run.load_cases(path)
