# ABOUTME: Guard (issue #225): assetutilities ships no SMYS/SMTS or steel-grade literals.
# ABOUTME: AST scan of src/assetutilities; one quarantined deprecated snapshot file is exempt.
"""Fail on any stray steel-grade strength literal in the assetutilities package.

assetutilities is generic: callers pass yield/tensile strengths in, or pass a
grade table they own. This module scans every non-test ``.py`` file under
``src/assetutilities`` with :mod:`ast` (so comments and docstrings are ignored)
and flags:

* a numeric literal bound to a strength-named target, i.e. a variable,
  attribute, keyword argument, dict key or parameter default named like
  ``smys*``, ``smts*``, ``smus*``, ``suts*``, ``FY_*``, ``f_y``, ``f_u``,
  ``*yield_strength*``, ``*tensile_strength*`` or ``*ultimate_strength*``;
* a string literal that is a steel-grade designation, e.g. ``"X52"``,
  ``"API 5L X65"``, ``"ASTM A36"``, ``"N80"``, ``"S355"``, ``"AH36"``;
* a name assigned a numeric literal (or an Enum member) that is a grade
  designation, e.g. ``X52 = 358e6`` or ``class G(Enum): N80 = 80_000``.

The only exemption is the deprecated snapshot
``constants/_legacy_steel_grades.py``, which is due for deletion in
``REMOVAL_VERSION``.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import assetutilities

PKG_ROOT = Path(assetutilities.__file__).resolve().parent
LEGACY_FILE = PKG_ROOT / "constants" / "_legacy_steel_grades.py"

# The deprecation shims are the only modules allowed to import the quarantine.
LEGACY_IMPORTERS = {
    "constants/__init__.py",
    "constants/materials.py",
    "constants/casing_grades.py",
    "calculations/pipeline_dnv.py",
    "calculations/casing_pipe.py",
}

STRENGTH_NAME = re.compile(
    r"(?i)(smys|smts|smus|suts|yield_strength|tensile_strength|ultimate_strength)"
    r"|^(fy|f_y|f_u)(_|$)"
)

_API5L = (
    r"X(?:42|46|52|56|60|65|70|80|90|100|120)"
    r"|L(?:245|290|320|360|390|415|450|485|555|625|690|830)"
)
_ASTM = r"A(?:36|53|106|333|516|572)(?:\s*(?:GR(?:ADE)?\.?\s*)?\d+)?"
_API5CT = r"H40|J55|K55|M65|N80(?:Q|-1)?|L80(?:-1|-13CR)?|C90|C95|T95|C110|P110|Q125|Q135"
_EN = r"S(?:235|275|355|420|460)(?:J[02R]|NL?|ML?)?"
_HULL = r"[ADEF]H(?:32|36|40)"
GRADE = re.compile(
    rf"(?i)^(?:API\s*5L\s*|API\s*5CT\s*|ASTM\s*|EN\s*10025(?:-2)?\s*)?"
    rf"(?:{_API5L}|{_ASTM}|{_API5CT}|{_EN}|{_HULL})$"
)
_GRADE_PREFIX = re.compile(r"(?i)\b(API\s*5L|API\s*5CT|ASTM\s*A\d)")


# ---------------------------------------------------------------------------
# Scanner
# ---------------------------------------------------------------------------

def _is_num_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.UnaryOp):
        return _is_num_literal(node.operand)
    if isinstance(node, ast.BinOp):
        return _is_num_literal(node.left) and _is_num_literal(node.right)
    return False


def _target_names(target: ast.AST) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Attribute):
        return [target.attr]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for elt in target.elts for n in _target_names(elt)]
    return []


def _is_grade(text: str) -> bool:
    s = text.strip()
    return bool(GRADE.match(s)) or bool(_GRADE_PREFIX.search(s))


def _docstring_ids(tree: ast.AST) -> set[int]:
    """ids of bare string-expression statements (docstrings, attribute docs)."""
    return {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }


def scan_source(source: str, filename: str = "<src>") -> list[str]:
    """Return ``"file:line: reason"`` findings for steel-grade literals in ``source``."""
    tree = ast.parse(source, filename=filename)
    docstrings = _docstring_ids(tree)
    findings: list[str] = []

    def flag(node: ast.AST, reason: str) -> None:
        findings.append(f"{filename}:{getattr(node, 'lineno', '?')}: {reason}")

    for node in ast.walk(tree):
        # Assignments: strength-named or grade-named targets bound to numbers.
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if _is_num_literal(node.value):
                for name in (n for t in targets for n in _target_names(t)):
                    if STRENGTH_NAME.search(name):
                        flag(node, f"strength literal assigned to {name!r}")
                    elif _is_grade(name):
                        flag(node, f"grade-named constant {name!r}")

        # Enum members named like steel grades (value can be anything).
        elif isinstance(node, ast.ClassDef) and any(
            (isinstance(b, ast.Name) and b.id.endswith("Enum"))
            or (isinstance(b, ast.Attribute) and b.attr.endswith("Enum"))
            for b in node.bases
        ):
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    for name in (n for t in stmt.targets for n in _target_names(t)):
                        if _is_grade(name):
                            flag(stmt, f"grade Enum member {node.name}.{name}")

        # Keyword arguments: smys_pa=358e6, f_y=...
        elif isinstance(node, ast.keyword):
            if node.arg and STRENGTH_NAME.search(node.arg) and _is_num_literal(node.value):
                flag(node.value, f"strength literal passed as {node.arg}=")

        # Dict entries: {"f_y": 358e6}
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and STRENGTH_NAME.search(key.value)
                    and _is_num_literal(value)
                ):
                    flag(key, f"strength literal under dict key {key.value!r}")

        # Parameter defaults: def f(f_y=358e6)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = node.args
            positional = a.posonlyargs + a.args
            pairs = list(zip(positional[len(positional) - len(a.defaults):], a.defaults))
            pairs += [(arg, d) for arg, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
            for arg, default in pairs:
                if STRENGTH_NAME.search(arg.arg) and _is_num_literal(default):
                    flag(default, f"strength literal default for parameter {arg.arg!r}")

        # Grade designation strings anywhere in code (not docstrings/comments).
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and _is_grade(node.value)
        ):
            flag(node, f"steel-grade designation string {node.value!r}")

    return findings


def _package_files() -> list[Path]:
    return sorted(
        p for p in PKG_ROOT.rglob("*.py")
        if "tests" not in p.relative_to(PKG_ROOT).parts
    )


def _rel(path: Path) -> str:
    return path.relative_to(PKG_ROOT).as_posix()


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", text)[:3])


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------

def test_package_has_no_steel_grade_literals():
    findings = []
    for path in _package_files():
        if path == LEGACY_FILE:
            continue
        findings += scan_source(path.read_text(encoding="utf-8"), _rel(path))
    assert not findings, (
        "Steel-grade strength literals found in assetutilities (issue #225). "
        "assetutilities is generic: take SMYS/SMTS as a caller input or from a "
        "caller-supplied table.\n" + "\n".join(findings)
    )


def test_only_the_deprecation_shims_import_the_legacy_snapshot():
    importers = set()
    for path in _package_files():
        if path == LEGACY_FILE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if any("_legacy_steel_grades" in n for n in names):
                importers.add(_rel(path))
    assert importers <= LEGACY_IMPORTERS, (
        f"New dependency on the deprecated grade snapshot: {sorted(importers - LEGACY_IMPORTERS)}"
    )


def test_package_imports_nothing_from_digitalmodel():
    offenders = []
    for path in sorted(PKG_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                mods = [node.module or ""]
            elif isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            if any(m == "digitalmodel" or m.startswith("digitalmodel.") for m in mods):
                offenders.append(f"{_rel(path)}:{node.lineno}")
    assert not offenders, f"assetutilities must not import digitalmodel: {offenders}"


def test_legacy_snapshot_is_deleted_by_its_removal_version():
    if not LEGACY_FILE.exists():
        return
    from assetutilities.constants import _legacy_steel_grades as legacy

    assert _version_tuple(assetutilities.__version__) < _version_tuple(legacy.REMOVAL_VERSION), (
        f"assetutilities {assetutilities.__version__} has reached "
        f"{legacy.REMOVAL_VERSION}: delete constants/_legacy_steel_grades.py and its shims."
    )


# ---------------------------------------------------------------------------
# The scanner itself catches what it must, and nothing generic
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "snippet",
    [
        "FY_X52 = 359e6",
        "SMYS_X52_MPA = 358",
        "smys_pa: float = 52 * 6.894757e6",
        "grades = {'X52': {'f_y': 358e6}}",
        "MATERIALS = {'API 5L X65': 448}",
        "g = SteelGrade(name='g', smys_pa=359e6, smus_pa=None, reference='')",
        "rec = Grade('n', smys_mpa=552, suts_mpa=689)",
        "def burst(D, t, f_y=358e6):\n    return f_y",
        "def burst(D, t, *, smys=-358e6):\n    return smys",
        "class G(Enum):\n    N80 = 80_000",
        "class G(enum.Enum):\n    X52 = 'x'",
        "X52 = 358e6",
        "lookup('ASTM A36')",
        "lookup('S355')",
        "lookup('AH36')",
        "self.yield_strength_psi = 80000",
    ],
)
def test_scanner_flags_steel_grade_literals(snippet):
    assert scan_source(snippet), f"scanner missed: {snippet!r}"


@pytest.mark.parametrize(
    "snippet",
    [
        "f_y = inputs['f_y']",
        "smys_pa = smys_mpa * 1e6",
        "def burst(D, t, f_y, f_u, alpha_fab=0.85):\n    return f_y",
        "E_STEEL = 207e9",
        "RHO_STEEL = 7850.0",
        "UNIT_CATEGORY = {'yield_strength': 'stress'}",
        "'''Example: get_steel_grade('API 5L X52', table)'''",
        "def f():\n    '''Rated for X65 line pipe.'''\n    return 1",
        "# FY_X52 = 358e6  (comment)\nx = 1",
        "cell = 'B12'",
        "keys = {55_000: (2.991, 0.0541, 1206)}",
    ],
)
def test_scanner_ignores_generic_code(snippet):
    assert scan_source(snippet) == []


def test_scanner_detects_the_quarantined_snapshot():
    """The exempt file is exactly the kind of table the guard exists to catch."""
    findings = scan_source(LEGACY_FILE.read_text(encoding="utf-8"), _rel(LEGACY_FILE))
    assert len(findings) >= 30, findings
