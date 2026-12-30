"""Exercise the caller audit on real Git objects, independent of the working tree."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.reusable.audit_downstream_callers import findings

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts/reusable/audit_downstream_callers.py"
)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


@pytest.fixture
def snapshot(tmp_path):
    repo = tmp_path / "consumer"
    package = repo / "src" / "app"
    package.mkdir(parents=True)
    (package / "bridge.py").write_text(
        "from shared.io import load as read\n__all__ = ['read']\n"
    )
    (package / "__init__.py").write_text(
        "from .bridge import read as fetch\nfrom . import bridge\n"
    )
    (package / "cycle.py").write_text(
        "from .cycle import second as first\nfrom .cycle import first as second\nfirst()\n"
    )
    (package / "use.py").write_text(
        "from app import fetch as get\n"
        "import shared.io as io\n"
        "from shared.io import Reader as R\n"
        "get()\n"
        "alias = io.load\n"
        "alias()\n"
        "def run():\n"
        "    reader = R()\n"
        "    reader.lookup()\n"
        "def shadow(get):\n"
        "    get()\n"
        "from other import Reader\n"
        "Reader().lookup()\n"
        "def load(): pass\n"
        "load()  # io.load()\n"
        "class Local:\n"
        "    async def lookup(self): pass\n"
        "import shared.unrelated\n"
        "import shared.io\n"
        "result = shared.io.load()\n"
        "result()\n"
        "R('argument omitted').lookup()\n"
        "from app import bridge\n"
        "bridge.read()\n"
        "from shared.io import *\n"
        "raise RuntimeError('never execute a consumer')\n"
    )
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "snapshot")
    revision = git(repo, "rev-parse", "HEAD")
    (package / "use.py").write_text("invalid working tree!\n")
    return {
        "symbols": ["shared.io.load", "shared.io.Reader.lookup"],
        "consumers": [{"path": "consumer", "revision": revision, "source": "src"}],
    }


def audit(tmp_path, config):
    path = tmp_path / "callers.yaml"
    path.write_text(yaml.safe_dump(config) if isinstance(config, dict) else config)
    return subprocess.run(
        [sys.executable, SCRIPT, path], capture_output=True, text=True, check=False
    )


def test_trace_reexports_instances_and_local_definitions(tmp_path, snapshot):
    result = audit(tmp_path, snapshot)
    assert result.returncode == 0, result.stderr
    report = result.stdout
    assert snapshot["consumers"][0]["revision"] in report
    assert "re-export | `src/app/bridge.py:1`" in report
    assert "re-export | `src/app/__init__.py:1`" in report
    assert "import | `src/app/use.py:1`" in report
    for line in (4, 6, 9, 20, 22, 24):
        assert f"call | `src/app/use.py:{line}`" in report
    for line in (11, 13, 15, 21):
        assert f"call | `src/app/use.py:{line}`" not in report
    for line in (14, 17):
        assert f"possible copy (review) | `src/app/use.py:{line}`" in report
    assert "src/app/use.py:18" not in report
    assert "alias | `src/app/use.py:20`" not in report
    assert "argument omitted" not in report
    assert "cycle.py" not in report
    assert "wildcard (review) | `src/app/use.py:25`" in report
    assert "equivalence" in report
    assert "control flow" in report


def test_repeatable_and_multiple_consumers(tmp_path, snapshot):
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "consumer", "other")
    snapshot["consumers"].append({"path": other.name, "revision": "HEAD"})
    first = audit(tmp_path, snapshot)
    assert first.returncode == 0, first.stderr
    assert first.stdout.count("src/app/use.py:14") == 2
    assert audit(tmp_path, snapshot).stdout == first.stdout


@pytest.mark.parametrize(
    "field,value",
    [
        ("revision", "--help"),
        ("revision", "missing"),
        ("source", "../outside"),
        ("source", "absent"),
        ("path", "consumer/src"),
        ("path", "missing"),
    ],
)
def test_bad_second_consumer_has_no_partial_report(tmp_path, snapshot, field, value):
    snapshot["consumers"].append({**snapshot["consumers"][0], field: value})
    result = audit(tmp_path, snapshot)
    assert result.returncode != 0 and field in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "!!python/object:builtins.object {}",
        "symbols: []\nsymbols: [x.y]\nconsumers: []",
        "symbols: [bad-name]\nconsumers: [{path: ., revision: HEAD}]",
    ],
)
def test_invalid_yaml(tmp_path, bad):
    result = audit(tmp_path, bad)
    assert result.returncode != 0 and "error" in result.stderr
    assert not result.stdout


def test_broken_source_fails_closed(tmp_path, snapshot):
    repo = tmp_path / "consumer"
    git(repo, "commit", "-qam", "broken")
    pinned = audit(tmp_path, snapshot)
    assert pinned.returncode == 0 and "src/app/use.py:4" in pinned.stdout
    snapshot["consumers"][0]["revision"] = "HEAD"
    result = audit(tmp_path, snapshot)
    assert result.returncode != 0 and "src/app/use.py" in result.stderr
    assert not result.stdout


def test_no_match_and_dirty_revision(tmp_path, snapshot):
    snapshot["symbols"] = ["unrelated.api.load_other"]
    result = audit(tmp_path, snapshot)
    assert result.returncode == 0, result.stderr
    assert "no static matches" in result.stdout


def test_reject_source_symlinks(tmp_path, snapshot):
    repo = tmp_path / "consumer"
    git(repo, "restore", "src")
    (repo / "src/link.py").symlink_to("app/use.py")
    git(repo, "add", "src/link.py")
    git(repo, "commit", "-qm", "link")
    snapshot["consumers"][0]["revision"] = "HEAD"
    result = audit(tmp_path, snapshot)
    assert result.returncode != 0 and "src/link.py" in result.stderr
    assert not result.stdout


def one_file(tmp_path, symbol, text):
    repo = tmp_path / "single"
    repo.mkdir()
    (repo / "use.py").write_text(text)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "snapshot")
    config = {
        "symbols": [symbol],
        "consumers": [{"path": "single", "revision": "HEAD"}],
    }
    result = audit(tmp_path, config)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_public_reexport_path_matches_its_callers(tmp_path, snapshot):
    snapshot["symbols"] = ["app.fetch"]
    report = audit(tmp_path, snapshot).stdout
    assert "| `app.fetch` | import | `src/app/use.py:1`" in report
    assert "| `app.fetch` | call | `src/app/use.py:4`" in report
    assert "no static matches" not in report


@pytest.mark.parametrize(
    "symbol,text,line",
    [
        # Method bodies skip the class namespace.
        (
            "math.sqrt",
            "from math import sqrt\nclass C:\n"
            "    def sqrt(self, x): return sqrt(x)\nanswer = C().sqrt(9)\n",
            3,
        ),
        # A function body sees module bindings made after its definition.
        (
            "math.sqrt",
            "def run(): return sqrt(9)\nfrom math import sqrt\nanswer = run()\n",
            1,
        ),
        # Lambdas, nested functions and methods of nested classes too.
        (
            "math.sqrt",
            "def outer():\n    class C:\n        sqrt = None\n"
            "        f = lambda self: sqrt(4)\n    return C\nfrom math import sqrt\n",
            4,
        ),
        # Calls inside assignment targets run.
        (
            "logging.getLogger",
            "from logging import getLogger\ngetLogger('worker').disabled = True\n",
            2,
        ),
        (
            "logging.getLogger",
            "from logging import getLogger\ngetLogger('w').level: int = 10\n",
            2,
        ),
        (
            "logging.getLogger",
            "from logging import getLogger\nx = {}\nx[getLogger('w')] = y = 1\n",
            3,
        ),
    ],
)
def test_calls_found_through_scopes_and_targets(tmp_path, symbol, text, line):
    assert f"| `{symbol}` | call | `use.py:{line}`" in one_file(tmp_path, symbol, text)


@pytest.mark.parametrize(
    "text",
    [
        # A parameter shadows the module import in a deferred body.
        "from math import sqrt\ndef run(sqrt): return sqrt(9)\n",
        "from math import sqrt\nrun = lambda *sqrt: sqrt(9)\n",
        # Module code runs in order: the local definition wins here.
        "from math import sqrt\ndef sqrt(x): return x\nsqrt(9)\n",
    ],
)
def test_shadowed_names_are_not_calls(tmp_path, text):
    report = one_file(tmp_path, "math.sqrt", text)
    assert "| call |" not in report


def test_explicit_public_reexport_matches_local_callers(tmp_path):
    # Round 3 point 1: the public name app.root is the provider math.sqrt.
    repo = tmp_path / "single"
    (repo / "src/app").mkdir(parents=True)
    (repo / "src/app/__init__.py").write_text(
        "from math import sqrt as root\n__all__ = ['root']\nanswer = root(9)\n"
    )
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "snapshot")
    config = {
        "symbols": ["app.root", "math.sqrt"],
        "consumers": [{"path": "single", "revision": "HEAD", "source": "src"}],
    }
    result = audit(tmp_path, config)
    assert result.returncode == 0, result.stderr
    for symbol in ("app.root", "math.sqrt"):
        assert f"| `{symbol}` | re-export | `src/app/__init__.py:1`" in result.stdout
        assert f"| `{symbol}` | call | `src/app/__init__.py:3`" in result.stdout
    assert "no static matches" not in result.stdout


@pytest.mark.parametrize(
    "symbol,text,line",
    [
        # Round 3 point 2: comprehension bodies skip the class namespace.
        (
            "math.sqrt",
            "from math import sqrt\nclass C:\n    sqrt = None\n"
            "    roots = [sqrt(x) for x in (9,)]\n",
            4,
        ),
        (
            "math.sqrt",
            "from math import sqrt\nclass C:\n    sqrt = None\n"
            "    roots = list(sqrt(x) for x in (9,))\n",
            4,
        ),
        (
            "math.sqrt",
            "from math import sqrt\nclass C:\n    sqrt = None\n"
            "    roots = {x: sqrt(x) for x in (9,)}\n",
            4,
        ),
        # A generator body runs later and sees a later module import.
        (
            "math.sqrt",
            "g = (sqrt(x) for x in [9])\nfrom math import sqrt\nanswer = next(g)\n",
            1,
        ),
        # The first iterable runs now, in the class namespace.
        (
            "math.sqrt",
            "from math import sqrt\nclass C:\n    roots = [x for x in (sqrt(9),)]\n",
            3,
        ),
        # Round 3 point 3: return annotations run when the function is defined.
        (
            "typing.NamedTuple",
            "from typing import NamedTuple\n"
            "def run() -> NamedTuple('Output', [('value', int)]): pass\n",
            2,
        ),
        # Round 3 point 4: the base and body see the previous binding.
        (
            "collections.Counter",
            "from collections import Counter\nclass Counter(Counter):\n"
            "    empty = Counter()\n",
            3,
        ),
        # Round 3 point 5: unpacked assignments and named expressions.
        (
            "math.sqrt",
            "import math\nroot, power = math.sqrt, math.pow\nanswer = root(9)\n",
            3,
        ),
        (
            "math.sqrt",
            "import math\n[root, (power, _)] = math.sqrt, (math.pow, 1)\nroot(9)\n",
            3,
        ),
        ("math.sqrt", "import math\nanswer = (root := math.sqrt)(9)\n", 2),
        ("math.sqrt", "import math\nif (root := math.sqrt):\n    root(9)\n", 3),
        # A named expression in a comprehension binds the enclosing scope.
        (
            "math.sqrt",
            "import math\n[(root := math.sqrt) for _ in (1,)]\nroot(9)\n",
            3,
        ),
    ],
)
def test_calls_found_in_comprehensions_annotations_and_unpacking(
    tmp_path, symbol, text, line
):
    assert f"| `{symbol}` | call | `use.py:{line}`" in one_file(tmp_path, symbol, text)


@pytest.mark.parametrize(
    "text",
    [
        # Comprehension targets and unpacked names shadow the import.
        "from math import sqrt\nroots = [sqrt(9) for sqrt in (abs,)]\n",
        "from math import sqrt\nsqrt, power = abs, pow\nsqrt(9)\n",
        "from math import sqrt\nsqrt, *rest = abs, pow\nsqrt(9)\n",
        "from math import sqrt\n(sqrt := abs)\nsqrt(9)\n",
        # After the class statement, the name is the new class.
        "from math import sqrt\nclass sqrt: pass\nsqrt(9)\n",
    ],
)
def test_rebound_names_are_not_calls(tmp_path, text):
    assert "| call |" not in one_file(tmp_path, "math.sqrt", text)


@pytest.mark.parametrize(
    "source,public,provider,call_line",
    [
        (
            "from math import sqrt as root\n__all__: list[str] = ['root']\nroot(9)",
            "app.root",
            "math.sqrt",
            3,
        ),
        (
            "from math import sqrt as root\n__all__ = []\n__all__ += ['root']\nroot(9)",
            "app.root",
            "math.sqrt",
            4,
        ),
        (
            "import math\n__all__ = ['math']\nmath.sqrt(9)",
            "app.math.sqrt",
            "math.sqrt",
            3,
        ),
        (
            "import xml.etree.ElementTree\n__all__ = ['xml']\n"
            "xml.etree.ElementTree.fromstring('<x/>')",
            "app.xml.etree.ElementTree.fromstring",
            "xml.etree.ElementTree.fromstring",
            3,
        ),
    ],
)
def test_public_import_paths(source, public, provider, call_line):
    symbols = [public, provider]
    rows = findings([("src/app.py", ast.parse(source))], "src", symbols)
    for symbol in symbols:
        assert [(line, kind) for _, line, name, kind, _ in rows if name == symbol] == [
            (1, "re-export"),
            (call_line, "call"),
        ]


@pytest.mark.parametrize(
    "assignment",
    [
        "sqrt, floor = floor, sqrt",
        "sqrt, [floor, _] = floor, [sqrt, 0]",
        "sqrt, *rest, floor = floor, 0, sqrt",
        "sqrt = _, floor = floor, sqrt",
    ],
)
def test_unpack_uses_original_bindings(assignment):
    source = f"from math import sqrt, floor\n{assignment}\nanswer = floor(9)"
    symbols = ["math.sqrt", "math.floor"]
    rows = findings([("src/app.py", ast.parse(source))], "src", symbols)
    assert [row for row in rows if row[3] == "call"] == [
        ("src/app.py", 3, "math.sqrt", "call", "floor")
    ]


@pytest.mark.parametrize(
    "assignment",
    [
        "root, *rest = math.sqrt, math.floor",
        "*rest, root = math.floor, math.sqrt",
        "_, *rest, root = math.floor, math.sqrt",
        "[(root := math.sqrt) for _ in (1,)]",
        "next((root := math.sqrt) for _ in (1,))",
        "{(root := math.sqrt) for _ in (1,)}",
        "{x: (root := math.sqrt) for x in (1,)}",
    ],
)
def test_public_assignments_keep_both_paths(assignment):
    source = f"import math\n__all__ = ['root']\n{assignment}\nanswer = root(9)"
    symbols = ["app.root", "math.sqrt"]
    rows = findings([("src/app.py", ast.parse(source))], "src", symbols)
    for symbol in symbols:
        assert ("src/app.py", 3, symbol, "re-export", "root") in rows
        assert ("src/app.py", 4, symbol, "call", "root") in rows


def test_exported_instance_methods_match_local_and_imported_calls():
    files = [
        (
            "src/app.py",
            ast.parse(
                "from pathlib import Path\n"
                "__all__ = ['root']\n"
                "root = Path('.')\n"
                "answer = root.exists()\n"
                "def check(): return root.exists()\n"
            ),
        ),
        ("src/use.py", ast.parse("from app import root\nroot.exists()")),
    ]
    methods = ["app.root.exists", "pathlib.Path.exists"]
    rows = findings(files, "src", [*methods, "pathlib.Path"])
    for symbol in methods:
        assert ("src/app.py", 4, symbol, "call", "root.exists") in rows
        assert ("src/app.py", 5, symbol, "call", "root.exists") in rows
        assert ("src/use.py", 2, symbol, "call", "root.exists") in rows
    assert ("src/app.py", 3, "app.root.exists", "re-export", "root") in rows


def test_exported_callable_instance_is_distinct_from_its_constructor():
    source = (
        "from functools import partial\n"
        "__all__ = ['double']\n"
        "double = partial(int.__mul__, 2)\n"
        "double(3)\n"
    )
    rows = findings(
        [("src/app.py", ast.parse(source))], "src", ["app.double", "functools.partial"]
    )
    assert [row for row in rows if row[1] >= 3] == [
        ("src/app.py", 3, "app.double", "re-export", "double"),
        ("src/app.py", 3, "functools.partial", "call", "partial"),
        ("src/app.py", 4, "app.double", "call", "double"),
    ]


def test_generator_assignment_stays_in_containing_function():
    source = (
        "import math\n__all__ = ['root']\nroot = abs\ndef run():\n"
        "    next((root := math.sqrt) for _ in (1,))\n"
        "    return root(9)\n"
        "root(9)\n"
    )
    rows = findings(
        [("src/app.py", ast.parse(source))], "src", ["app.root", "math.sqrt"]
    )
    assert [row for row in rows if row[3] == "call"] == [
        ("src/app.py", 6, "math.sqrt", "call", "root")
    ]


def test_generator_may_not_have_run_yet():
    source = (
        "from math import sqrt as root, floor\n"
        "g = ((root := floor) for _ in (1,))\n"
        "root(9)\nnext(g)\nroot(9)\n"
    )
    rows = findings(
        [("src/app.py", ast.parse(source))], "src", ["math.sqrt", "math.floor"]
    )
    assert ("src/app.py", 3, "math.sqrt", "call", "root") in rows
    assert ("src/app.py", 5, "math.floor", "call", "root") in rows


def test_same_named_provider_module():
    files = [
        ("pkg/__init__.py", ast.parse("from .X import X")),
        ("pkg/X.py", ast.parse("def X(): pass")),
        ("use.py", ast.parse("from pkg import X\nX()")),
    ]
    for symbol in ("pkg.X", "pkg.X.X"):
        assert ("use.py", 2, symbol, "call", "X") in findings(files, ".", [symbol])


def test_optional_import_survives_none_fallback():
    files = [
        (
            "bridge.py",
            ast.parse(
                "try:\n    from shared import F\nexcept ImportError:\n    F = None\nF()"
            ),
        ),
        ("use.py", ast.parse("from bridge import F\nF()")),
    ]
    rows = findings(files, ".", ["shared.F"])
    assert {(path, line) for path, line, _, kind, _ in rows if kind == "call"} == {
        ("bridge.py", 5),
        ("use.py", 2),
    }


def test_bare_class_decorator_is_a_call(tmp_path):
    report = one_file(
        tmp_path,
        "dataclasses.dataclass",
        "from dataclasses import dataclass\n"
        "@dataclass\nclass Reading:\n    value: int\n"
        "answer = Reading(9).value\n",
    )
    assert "| `dataclasses.dataclass` | call | `use.py:2` | `dataclass` |" in report


def test_function_decorators_use_definition_scope_and_reexports():
    files = [
        ("app/__init__.py", ast.parse("from functools import cache as memo")),
        (
            "use.py",
            ast.parse(
                "from app import memo as remember\n"
                "import app as api\n"
                "from functools import lru_cache\n"
                "@remember\n"
                "def read(): pass\n"
                "@api.memo\n"
                "@lru_cache(maxsize=8)\n"
                "async def fetch(): pass\n"
                "def outer(remember):\n"
                "    @remember\n"
                "    def local(): pass\n"
            ),
        ),
    ]
    rows = findings(files, ".", ["app.memo", "functools.cache", "functools.lru_cache"])
    assert [row for row in rows if row[3] == "call"] == [
        ("use.py", 4, "app.memo", "call", "remember"),
        ("use.py", 4, "functools.cache", "call", "remember"),
        ("use.py", 6, "app.memo", "call", "api.memo"),
        ("use.py", 6, "functools.cache", "call", "api.memo"),
        ("use.py", 7, "functools.lru_cache", "call", "lru_cache"),
    ]
