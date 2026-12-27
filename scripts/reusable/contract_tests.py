#!/usr/bin/env python3
"""Generate standalone pytest contracts from reviewed YAML. See tests/fixtures/contract_tests.

Use module:callable in src/ for calls, optional MCP validate(**inputs) and
benchmark factories. Review those functions before running the tests. Generation
never imports them. An empty output path means the whole return value, otherwise
use dotted keys, attributes or indices. Numerical comparisons require explicit
tolerances (rel, abs, or per-output overrides). To review a change, generate
into a fresh root and diff. Existing files must be byte-identical.

mcp: see pressure.yaml and cost.yaml. Supply a closed object schema of numbers,
integers, strings, booleans or typed arrays. Give a basis for every independent
example. Validators raise ValueError with .field or a leading argument name.
numeric: see numeric_contracts.yaml. List accepted and refused types explicitly.
Use dotted fields for nested mappings. Expected values are optional, with no
numerical claim made when absent. Use an exactly representable probe baseline.
promote: pass cases.yaml and --ids ids.txt (one current ID per line). Copies
only selected cases, including any reviewed or_raises and message pattern.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import inspect
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from pprint import pformat
from typing import TYPE_CHECKING

import numpy as np
from ruamel.yaml import YAML, YAMLError
from ruamel.yaml.events import AliasEvent

# These names live in the generated modules. Running the generator itself
# never requires pytest or an installed copy of the target package.
if TYPE_CHECKING:
    from importlib.metadata import version
    from pkgutil import resolve_name

    import pytest


EXAMPLE = (
    "python scripts/reusable/contract_tests.py numeric "
    "tests/fixtures/contract_tests/numeric_contracts.yaml --out .cache/contracts --dry"
)
SRC = Path(__file__).resolve().parents[2] / "src"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keys(row, required, optional=""):
    require(isinstance(row, dict), f"expected a mapping with {required}")
    missing = set(required.split()) - row.keys()
    extra = row.keys() - set((required + " " + optional).split())
    require(not missing and not extra, f"missing {sorted(missing)}, unknown {sorted(extra)}")


def label(value):
    require(isinstance(value, str) and value.strip(), f"expected nonempty text, got {value!r}")
    return value


def rows(values, key):
    require(isinstance(values, list) and values, f"expected nonempty list with {key}")
    indexed = {}
    for row in values:
        name = label(row[key])
        require(name not in indexed, f"duplicate {key}: {name}")
        indexed[name] = row
    return indexed


@lru_cache
def definitions(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body


def target(name, *, require_class=False):
    """Check local definitions without importing code from the reviewed spec."""
    module, sep, attr = label(name).partition(":")
    parts = module.split(".")
    require(
        sep and all(s.isidentifier() and not s.startswith("__") for s in parts + attr.split(".")),
        f"unsafe callable {name!r}",
    )
    path = SRC.joinpath(*parts)
    file = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
    require(
        file.is_file() and file.resolve().is_relative_to(SRC),
        f"missing source module {module} in src/",
    )
    scope = definitions(file)
    for step in attr.split("."):
        node = next(
            (
                item
                for item in scope
                if isinstance(item, (ast.FunctionDef, ast.ClassDef)) and item.name == step
            ),
            None,
        )
        require(node is not None, f"missing callable {name} in {file.name}")
        scope = node.body if isinstance(node, ast.ClassDef) else []
    if require_class:
        require(isinstance(node, ast.ClassDef), f"expected an exception class for {name}")
    return file.parent.relative_to(SRC.parent)


def exception(name):
    cls = getattr(builtins, label(name), None)
    require(
        isinstance(cls, type) and issubclass(cls, Exception) and cls is not Exception,
        f"expected a specific exception type, got {name!r}",
    )


def check_outputs(case):
    expected = case["expected"]
    require(isinstance(expected, dict) and expected, "expected must name outputs")
    paths = case.get("outputs", {})
    require(isinstance(paths, dict) and paths.keys() <= expected.keys(), "unknown output")
    for path in paths.values():
        require(
            isinstance(path, str)
            and (
                not path
                or all(
                    (s.isidentifier() and not s.startswith("__")) or re.fullmatch("-?[0-9]+", s)
                    for s in path.split(".")
                )
            ),
            f"invalid output path {path!r}",
        )
    tol = case.get("tolerance", {})
    require(isinstance(tol, dict), "expected tolerance mapping")
    for key, value in tol.items():
        if isinstance(value, dict):
            require(key in expected and value, f"unknown or empty tolerance {key}")
            keys(value, "", "abs rel")
            limits = value.values()
        else:
            require(key in ("abs", "rel"), f"unknown tolerance {key}")
            limits = [value]
        for limit in limits:
            require(
                type(limit) in (int, float) and math.isfinite(limit) and limit >= 0,
                f"invalid tolerance {limit!r}",
            )
    for name, value in expected.items():
        label(name)
        require(value is None or type(value) in (str, bool, int, float), "expected scalar output")
        if type(value) in (float, int) and math.isfinite(value):
            require(
                any(type(tol.get(k)) in (float, int) for k in ("abs", "rel"))
                or isinstance(tol.get(name), dict),
                f"missing tolerance for {name}",
            )


# Copy only the needed helpers into each artifact so it works without this script,
# the benchmark checkout or any YAML files. Data is emitted as literals, never code.
def extract(value, path):
    for step in path.split(".") if path else ():
        if isinstance(value, dict):
            value = value[step]
        elif step.lstrip("-").isdigit():
            value = value[int(step)]
        else:
            value = getattr(value, step)
    return value


def compare(result, case):
    for name, expected in case["expected"].items():
        actual = extract(result, case.get("outputs", {}).get(name, ""))
        if isinstance(actual, (np.ndarray, np.generic)):
            actual = actual.item()
        if type(expected) in (float, int):
            assert type(actual) in (int, float), (name, actual)
            tol = case.get("tolerance", {})
            if isinstance(tol.get(name), dict):
                tol = tol[name]
            if math.isnan(expected):
                assert math.isnan(actual), (name, actual)
            else:
                assert actual == pytest.approx(
                    expected, rel=tol.get("rel", 0), abs=tol.get("abs", 0)
                ), name
        else:
            assert type(actual) is type(expected) and actual == expected, name


def build(value):
    if isinstance(value, list):
        return [build(v) for v in value]
    if not isinstance(value, dict):
        return value
    if "new" in value:
        return resolve_name(value["new"])(
            *build(value.get("args", [])), **build(value.get("kwargs", {}))
        )
    if "np" in value:
        return np.dtype(value["np"]).type(value["value"])
    if "array" in value:
        return np.asarray(value["array"], dtype=value.get("dtype", float))
    for key in ("linspace", "sin_linspace"):
        if key in value:
            grid = np.linspace(*value[key])
            return np.sin(grid) if key == "sin_linspace" else grid
    return {k: build(v) for k, v in value.items()}


def check_value(value):
    if isinstance(value, list):
        for item in value:
            check_value(item)
    elif isinstance(value, dict):
        if "new" in value:
            keys(value, "new", "args kwargs")
            target(value["new"])
            require(
                isinstance(value.get("args", []), list)
                and isinstance(value.get("kwargs", {}), dict),
                "invalid factory arguments",
            )
            check_value(value.get("args"))
            check_value(value.get("kwargs"))
        elif "np" in value or "array" in value:
            if "np" in value:
                keys(value, "np value")
                dtype = np.dtype(label(value["np"]))
            else:
                keys(value, "array", "dtype")
                dtype = np.dtype(label(value.get("dtype", "float64")))
            require(dtype.kind in "biufc", f"unsupported dtype {dtype}")
            raw = value.get("value", value.get("array"))
            require(
                ("array" in value and isinstance(raw, list))
                or ("np" in value and type(raw) in (bool, int, float)),
                "invalid NumPy value",
            )
            built = build(value)
            if dtype.kind in "iub":
                require(np.array_equal(raw, built), f"lossy cast to {dtype}")
        elif "linspace" in value or "sin_linspace" in value:
            grid = value.get("linspace", value.get("sin_linspace"))
            require(
                len(value) == 1
                and isinstance(grid, list)
                and len(grid) == 3
                and type(grid[2]) is int
                and 0 <= grid[2] <= 1_000_000
                and all(type(v) in (int, float) for v in grid[:2]),
                "invalid linspace",
            )
        else:
            for item in value.values():
                check_value(item)


def test_benchmark(case):
    function = resolve_name(case["call"])
    kwargs = {k: build(v) for k, v in case["kwargs"].items()}
    if "raises" in case:
        with pytest.raises(getattr(builtins, case["raises"])) as caught:
            function(**kwargs)
        if "raises_match" in case:
            assert re.search(case["raises_match"], str(caught.value)), str(caught.value)
        return
    allowed = getattr(builtins, case["or_raises"]) if "or_raises" in case else ()
    try:
        result = function(**kwargs)
    except allowed as error:
        if "or_raises_match" in case:
            assert re.search(case["or_raises_match"], str(error)), str(error)
    else:
        compare(result, case)


def promote(data, ids):
    keys(data, "cases")
    known = rows(data["cases"], "id")
    renamed = {}
    for name, case in known.items():
        old_ids = case.get("renamed_from", [])
        require(isinstance(old_ids, list), "renamed_from must be a list")
        for old in old_ids:
            require(label(old) not in known and old not in renamed, f"ambiguous id {old}")
            renamed[old] = name
    require(ids.is_file(), f"missing ID list {ids}")
    selected = [s.strip() for s in ids.read_text(encoding="utf-8").splitlines() if s.strip()]
    require(selected and len(set(selected)) == len(selected), "empty or duplicate selected ids")
    missing = [
        f"{s} renamed to {renamed[s]}" if s in renamed else s for s in selected if s not in known
    ]
    require(not missing, "unknown benchmark ids: " + ", ".join(missing))
    cases = [known[s] for s in selected]
    for case in cases:
        common = "id call kwargs"
        metadata = "function source units hand_calculation renamed_from"
        if "raises" in case:
            keys(case, common + " raises", metadata + " raises_match")
        else:
            keys(
                case,
                common + " expected",
                metadata + " outputs tolerance or_raises or_raises_match",
            )
            check_outputs(case)
        for key in ("raises", "or_raises"):
            if key in case:
                exception(case[key])
            if key + "_match" in case:
                require(key in case, f"missing {key}")
                re.compile(label(case[key + "_match"]))
        target(case["call"])
        require(isinstance(case["kwargs"], dict), "expected kwargs mapping")
        if "units" in case:
            required = case["kwargs"].keys() | case.get("expected", {}).keys()
            require(required <= case["units"].keys(), f"missing units for {case['id']}")
        for value in case["kwargs"].values():
            check_value(value)
    return suite("benchmark_regressions", cases, test_benchmark, build)


def probe(kind, value):
    special = {
        "bool": lambda: True,
        "bool_false": lambda: False,
        "str": lambda: str(value),
        "none": lambda: None,
        "complex": lambda: complex(value, 1),
        "np.bool_": lambda: np.bool_(True),
        "np.datetime64": lambda: np.datetime64("2000-01-01"),
        "np.timedelta64": lambda: np.timedelta64(1, "ns"),
        "array": lambda: np.array([value]),
        "scalar_array": lambda: np.array(value),
        "object_array": lambda: np.array([value], dtype=object),
    }
    if kind in special:
        return special[kind]()
    if kind in ("int", "float"):
        cast = int if kind == "int" else float
    elif re.fullmatch(r"np\.(?:u?int(?:8|16|32|64)|float(?:16|32|64)|complex(?:64|128))", kind):
        cast = np.dtype(kind[3:]).type
    else:
        raise ValueError(f"unsupported numeric probe {kind!r}")
    number = cast(value)
    if (number.item() if isinstance(number, np.generic) else number) != value:
        raise ValueError(f"{kind} cannot represent baseline {value!r} exactly")
    return number


def test_contract(case):
    function = resolve_name(case["call"])
    kwargs = {k: build(v) for k, v in case["baseline"].items()}
    if "argument" in case:
        name = case["argument"]
        parent, _, key = name.rpartition(".")
        container = extract(kwargs, parent)
        container[key] = probe(case["kind"], container[key])
    if "raises" not in case:
        result = function(**kwargs)
        if "expected" in case:
            compare(result, case)
        return
    name = case["raises"]
    cls = resolve_name(name) if ":" in name else getattr(builtins, name)
    assert issubclass(cls, Exception) and cls is not Exception
    with pytest.raises(cls) as caught:
        function(**kwargs)
    error = caught.value
    assert type(error) is cls
    field = case["field"]
    if hasattr(error, "field"):
        assert error.field == field
    else:
        # _checks.py puts the rejected argument first; a later mention may be another field.
        assert re.match(re.escape(field) + r"(?![\w.])", str(error)), str(error)


def numeric(data):
    keys(data, "contracts")
    cases = []
    for contract in rows(data["contracts"], "call").values():
        keys(contract, "call baseline fields", "expected tolerance outputs")
        target(contract["call"])
        if contract.keys() & {"expected", "tolerance", "outputs"}:
            check_outputs(contract)
        baseline = contract["baseline"]
        fields = contract["fields"]
        require(
            isinstance(baseline, dict) and isinstance(fields, dict) and fields,
            "expected baseline and numeric field mappings",
        )
        for value in baseline.values():
            check_value(value)
        base = {k: v for k, v in contract.items() if k != "fields"}
        cases.append(dict(base, id=base["call"] + "-baseline"))
        for name, rule in fields.items():
            keys(rule, "accept reject raises field")
            if ":" in label(rule["raises"]):
                target(rule["raises"], require_class=True)
            else:
                exception(rule["raises"])
            label(rule["field"])
            require(all(step.isidentifier() for step in name.split(".")), f"invalid field {name}")
            value = extract(baseline, name)
            require(
                type(value) in (int, float) and math.isfinite(value),
                f"missing finite numeric baseline for {name}",
            )
            for group in ("accept", "reject"):
                require(isinstance(rule[group], list) and rule[group], f"empty {group} list")
                for kind in rule[group]:
                    probe(label(kind), value)
                    row = dict(base, id=f"{base['call']}-{name}-{kind}", argument=name, kind=kind)
                    if group == "reject":
                        row.update(raises=rule["raises"], field=rule["field"])
                    cases.append(row)
    rows(cases, "id")
    return suite("numeric_contracts", cases, test_contract, build, probe)


class ToolInputError(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(f"{field}: {message}")


def check_type(name, value, spec):
    kind = spec["type"]
    if kind == "array":
        if not isinstance(value, list):
            raise ToolInputError(name, "expected array")
        for i, item in enumerate(value):
            check_type(f"{name}[{i}]", item, spec["items"])
        return
    valid = {
        "number": type(value) is int or (type(value) is float and math.isfinite(value)),
        "integer": type(value) is int,
        "string": isinstance(value, str),
        "boolean": isinstance(value, bool),
    }
    if not valid[kind]:
        raise ToolInputError(name, f"expected {kind}")


def check_payload(payload, schema):
    if not isinstance(payload, dict):
        raise ToolInputError("payload", "expected object")
    for name in schema["required"]:
        if name not in payload:
            raise ToolInputError(name, "required")
    for name, value in payload.items():
        if name not in schema["properties"]:
            raise ToolInputError(name, "unexpected field")
        check_type(name, value, schema["properties"][name])


def run_tool(payload, spec):
    check_payload(payload, spec["input_schema"])
    try:
        if "validate" in spec:
            resolve_name(spec["validate"])(**payload)
        raw = resolve_name(spec["call"])(**payload)
    except ValueError as error:
        field = getattr(error, "field", None)
        if field is None:
            field = next(
                (k for k in payload if re.match(re.escape(k) + r"(?=\W|$)", str(error))), None
            )
        if field is None:
            raise
        raise ToolInputError(field, str(error)) from error
    result = {name: extract(raw, path) for name, path in spec["outputs"].items()}
    envelope = dict(
        tool=spec["tool"],
        version=spec["version"],
        package_version=version(spec["call"].split(".")[0]),
        function=spec["call"],
        inputs=payload,
        result=result,
        units=spec["units"],
        source={"references": spec["references"]},
    )
    json.dumps(envelope, allow_nan=False)
    return envelope


def test_tool(case, adapter, fixture):
    tool = adapter["mcp_tool"]
    if "field" in case:
        with pytest.raises(adapter["ToolInputError"]) as caught:
            tool(case["input"])
        assert caught.value.field == case["field"]
        return
    reply = tool(case["input"])
    assert reply["tool"] == fixture["tool"]
    assert reply["version"] == fixture["version"] and reply["package_version"]
    assert reply["function"] == fixture["function"]
    assert reply["inputs"] == case["input"]
    assert reply["source"]["references"] == fixture["references"]
    assert reply["units"] == fixture["units"]
    assert reply["result"].keys() == case["expected"].keys()
    compare(reply["result"], dict(case, outputs={k: k for k in case["expected"]}))


def check_schema(spec):
    keys(spec, "type", "description items")
    if spec["type"] == "array":
        check_schema(spec["items"])
    else:
        require(
            spec["type"] in ("number", "integer", "string", "boolean") and "items" not in spec,
            f"unsupported property {spec}",
        )


def mcp(data):
    keys(
        data,
        "tool version call input_schema outputs units references examples",
        "validate refusals",
    )
    name = label(data["tool"])
    require(name.isidentifier() and not name.startswith("_"), "unsafe tool name")
    directory = target(data["call"])
    if "validate" in data:
        target(data["validate"])
    json.dumps(data, allow_nan=False)
    schema = data["input_schema"]
    keys(schema, "type required properties additionalProperties", "$schema title description")
    props = schema["properties"]
    required = schema["required"]
    require(
        schema["type"] == "object"
        and schema["additionalProperties"] is False
        and isinstance(props, dict)
        and isinstance(required, list)
        and len(set(required)) == len(required)
        and set(required) <= props.keys(),
        "invalid closed object schema",
    )
    for field, spec in props.items():
        require(field.isidentifier(), f"invalid argument {field}")
        check_schema(spec)
    outputs = data["outputs"]
    require(
        isinstance(outputs, dict)
        and outputs.keys() == data["units"].keys()
        and all(k.isidentifier() and label(v) for k, v in data["units"].items()),
        "each output needs a name and units",
    )
    refs = data["references"]
    require(isinstance(refs, list) and refs and all(map(label, refs)), "missing references")
    examples = data["examples"]
    refusals = data.get("refusals", [])
    rows(examples, "name")
    rows(examples + refusals, "name")
    for case in examples:
        keys(case, "name basis input expected tolerance")
        label(case["basis"])
        check_payload(case["input"], schema)
        require(case["expected"].keys() == outputs.keys(), "example must cover all outputs")
        check_outputs(dict(case, outputs=outputs))
    for case in refusals:
        keys(case, "name input field")
        label(case["field"])
    fixture_data = dict(
        tool=name,
        version=label(data["version"]),
        function=data["call"],
        references=refs,
        units=data["units"],
        cases=examples,
        refusals=refusals,
    )
    spec = {k: v for k, v in data.items() if k not in ("examples", "refusals")}
    path = directory / f"{name}_mcp.py"
    adapter_code = (
        "import json\nimport math\nimport re\nfrom importlib.metadata import version\n"
        "from pkgutil import resolve_name\n\n"
    )
    adapter_code += (
        "SPEC = "
        + pformat(spec)
        + """
TOOL_NAME = SPEC["tool"]
TOOL_VERSION = SPEC["version"]
INPUT_SCHEMA = SPEC["input_schema"]
FUNCTION = SPEC["call"]
"""
    )
    adapter_code += source(ToolInputError, check_type, check_payload, extract, run_tool)
    adapter_code += "\n\ndef mcp_tool(payload):\n    return run_tool(payload, SPEC)\n"
    fixture_path = Path(f"tests/fixtures/mcp/{name}.json")
    loader = f"""
import json
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
adapter = runpy.run_path(str(ROOT / {path.as_posix()!r}))
fixture = json.loads((ROOT / {fixture_path.as_posix()!r}).read_text(encoding="utf-8"))
CASES = fixture["cases"] + fixture["refusals"]
"""
    return {
        path: adapter_code,
        fixture_path: json.dumps(fixture_data, indent=2, allow_nan=False) + "\n",
        **suite(f"{name}_mcp", None, test_tool, loader=loader),
    }


def source(*functions):
    return "".join("\n\n" + inspect.getsource(fn) for fn in functions)


def suite(name, cases, test, *helpers, loader=None):
    code = "import math\nimport numpy as np\nimport pytest\n"
    if loader:
        code += loader
        key = "name"
    else:
        code += "import builtins\nimport re\nfrom pkgutil import resolve_name\n"
        # repr(float("inf")) and repr(float("nan")) are bare identifiers.
        code += "from math import inf, nan\n"
        code += "\nCASES = " + pformat(cases, width=98, sort_dicts=False) + "\n"
        key = "id"
    code += source(*helpers, extract, compare)
    code += f'\n\n@pytest.mark.parametrize("case", CASES, ids=[c["{key}"] for c in CASES])\n'
    if loader:
        code += '@pytest.mark.parametrize("adapter,fixture", [(adapter, fixture)], ids=[fixture["tool"]])\n'
    return {Path(f"tests/test_{name}.py"): code + inspect.getsource(test)}


def write(root, files, dry):
    pending = {}
    for relative, content in files.items():
        path = root / relative
        for parent in path.parents:
            require(
                not parent.is_symlink() and (not parent.exists() or parent.is_dir()),
                f"unsafe output directory {parent}",
            )
        if path.suffix == ".py":
            content = "# Generated by contract_tests.py from reviewed inputs.\n" + content
            compile(content, str(path), "exec")
        require(not path.is_symlink(), f"unsafe output link {path}")
        if path.exists():
            require(
                path.is_file() and path.read_bytes() == content.encode(),
                f"refusing to overwrite {path}",
            )
            print(f"unchanged {path}")
        else:
            pending[path] = content
    for path, content in pending.items():
        print(f"{'would create' if dry else 'create'} {path}")
        if not dry:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)


def read(path):
    require(path.is_file(), f"missing specification {path}")
    text = path.read_text(encoding="utf-8")
    yaml = YAML(typ="safe", pure=True)
    require(
        not any(isinstance(event, AliasEvent) for event in yaml.parse(text)),
        "YAML aliases are unsupported",
    )
    data = yaml.load(text)

    # Restrict YAML to scalar data, lists and string-keyed mappings.
    def check(item):
        if isinstance(item, dict):
            for k, v in item.items():
                label(k)
                check(v)
        elif isinstance(item, list):
            for v in item:
                check(v)
        else:
            require(item is None or type(item) in (bool, int, float, str), "unsupported YAML value")

    check(data)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Example: " + EXAMPLE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(required=True)
    for func, alias, help_text in (
        (
            mcp,
            "generate_mcp_adapter_contracts",
            "Generate an adapter, JSON fixture and pytest suite",
        ),
        (numeric, "generate_numeric_type_tests", "Test declared numeric acceptances and refusals"),
        (promote, "promote_benchmark_regressions", "Freeze selected benchmark cases in pytest"),
    ):
        sub = commands.add_parser(
            func.__name__, aliases=[alias], help=help_text, description=help_text
        )
        sub.set_defaults(generate=func)
        sub.add_argument("spec", type=Path, help="reviewed YAML file")
        sub.add_argument(
            "--out", type=Path, required=True, help="destination root for src/ and tests/"
        )
        sub.add_argument(
            "--dry", action="store_true", help="validate and list files without writing"
        )
        if func is promote:
            sub.add_argument(
                "--ids", type=Path, required=True, help="text file, one current ID per line"
            )
    args = parser.parse_args(argv)
    try:
        data = read(args.spec)
        files = promote(data, args.ids) if args.generate is promote else args.generate(data)
        write(args.out, files, args.dry)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OSError,
        OverflowError,
        SyntaxError,
        IndexError,
        RecursionError,
        re.error,
        YAMLError,
    ) as exc:
        parser.error(f"{args.spec}: {exc}")


if __name__ == "__main__":
    main()
