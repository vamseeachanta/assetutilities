#!/usr/bin/env python3
# ABOUTME: Single-source PR-gate test selector — maps changed files -> pytest targets.
# ABOUTME: Auto-discovers modules from the filesystem so new modules never drift.

"""Select pytest targets for the PR gate from a list of changed files.

Replaces the monolithic ``uv run python -m pytest tests`` job in
``.github/workflows/tests.yml`` with a per-domain fan-out: a PR runs one CI
job per touched domain instead of the whole tree. The module list is the
filesystem — a module is "mapped" iff ``tests/modules/<module>/`` exists.
Adding a module needs no CI edit, and the drift-guard test
(``tests/ci/test_select_test_targets.py``) fails if any
``tests/modules/<module>`` stops being selected.

Decision tree (first match wins):
  * a **core** path changed (engine, __main__, pyproject, uv.lock, conftest,
    pytest.ini, the workflow itself, this selector, base_configs, common) ->
    ``scope=full`` (whole tree fans out to every domain).
  * otherwise collect the modules touched under ``tests/modules/<m>/`` or the
    src homes (``src/assetutilities/<m>/``, ``src/assetutilities/modules/<m>/``,
    ``src/modules/<m>/``) — but only keep ones with a real
    ``tests/modules/<m>/`` dir — add the suites listed in ``SOURCE_ROUTES``
    for source whose tests live elsewhere, and route exact contract paths (e.g.
    ``config/repo_structure.yml`` -> ``tests/repo_structure``) ->
    ``scope=modules``. Integration source and test changes also select their
    non-module integration suite, retaining any existing module targets. Test
    code no rule claims is caught too: a top-level ``tests/test_*.py`` runs
    itself (``_root`` shard) and a file under another ``tests/<dir>/`` with
    tests runs that dir.
  * if nothing test-relevant changed (docs / reports / notebooks only)
    -> ``scope=skip`` — still runs the cheap always-on cross-cutting set so the
    required check passes fast, never the full tree.

The always-on set (``tests/unit`` — the common/core unit tests) always runs, so
the matrix is never empty.

Usage::

    python3 scripts/ci/select_test_targets.py --files-from changed.txt
    git diff --name-only BASE...HEAD | python3 scripts/ci/select_test_targets.py -
    python3 scripts/ci/select_test_targets.py --emit-matrix --files-from changed.txt
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Always-on cross-cutting set: the flat common/core unit suite. Runs for every
# PR (so the matrix is never empty) and is cheap.
ALWAYS_XDIST = [
    "tests/unit",
    "tests/data_store",
    "tests/hygiene",
    "tests/ci",
]

# Module domains that are WIP staging areas, not gating suites — never shard
# them into the CI matrix. `tests_wip` is a holding pen for not-yet-stable tests
# (e.g. plotly polar viz that errors in the engine).
MATRIX_IGNORE_DOMAINS = {
    "tests_wip",
}

# Changing any of these can affect every module -> run the whole tree.
CORE_EXACT = {
    "src/assetutilities/engine.py",
    "src/assetutilities/engine_registry.py",
    "src/assetutilities/__main__.py",
    "src/assetutilities/__init__.py",
    "src/assetutilities/math_helpers.py",
    "pyproject.toml",
    "uv.lock",
    "pytest.ini",
    "tests/conftest.py",
    ".github/actions/calculation-source/action.yml",
    ".github/workflows/tests.yml",
}
CORE_PREFIXES = (
    "src/assetutilities/base_configs/",
    "src/assetutilities/common/",
    "src/assetutilities/constants/",
    "src/assetutilities/units/",
    "scripts/ci/",  # selector and CI helpers -> fail safe to full
)

# Exact non-module paths that should run a specific contract suite.
CONTRACT_ROUTES = {
    "config/repo_structure.yml": "tests/repo_structure",
    "scripts/build_gallery.py": "tests/modules/gallery",
    "MODULE_STRUCTURE.md": "tests/docs",
    "docs/maps/assetutilities-operator-map.md": "tests/docs",
    "docs/registry/module-routing.yaml": "tests/docs",
    "docs/README.md": "tests/docs",
    "README.md": "tests/docs",
    "AGENTS.md": "tests/docs",
    "docs/sub_utilities/assets/style.css": "tests/modules/devtools",
    "scripts/reporting/generate_devtools_report.py": "tests/modules/devtools",
    "docs/reports/modules/adevtools/index.html": "tests/modules/devtools",
    "docs/reports/modules/adevtools/changes.json": "tests/modules/devtools",
    ".gitignore": "tests/evaluation",
    ".claude/settings.json": "tests/evaluation",
    ".claude/.gitignore": "tests/evaluation",
    ".claude/plugins": "tests/evaluation",
    ".compound-engineering": "tests/evaluation",
    "docs/.gitignore": "tests/evaluation",
    "docs/plans/.gitignore": "tests/evaluation",
    "docs/solutions/.gitignore": "tests/evaluation",
    "examples/.gitignore": "tests/evaluation",
    "examples/compound-engineering/.gitignore": "tests/evaluation",
}

# Additive routes for suites outside tests/modules/<module>.
CONTRACT_PREFIX_ROUTES = {
    "docs/reports/modules/acalculations/": "tests/modules/calculations",
    "docs/reports/modules/aconstants/": "tests/reports",
    "docs/reports/modules/aunits/": "tests/reports",
    "docs/reports/modules/adevtools/": "tests/modules/devtools",
    "scripts/reports/": "tests/reports",
    "scripts/reports/calculations_": "tests/modules/calculations",
    "scripts/reports/build_calculations_report.py": "tests/modules/calculations",
    ".compound-engineering/": "tests/evaluation",
    ".claude/plugins/": "tests/evaluation",
}

# Source whose tests are not (only) in tests/modules/<module>. A key ending in
# "/" covers a folder; any other key is one file. These add to the module home.
# audit_sources() fails when a source folder reaches no test at all.
SOURCE_ROUTES = {
    "src/assetutilities/cli/": ("tests/unit",),
    "src/assetutilities/data_inventory.py": ("tests/unit",),
    "src/assetutilities/modules/pdf_utilities/": (
        "tests/modules/edit_pdf",
        "tests/modules/read_pdf",
    ),
    "src/assetutilities/workflow_api/": (
        "tests/modules/gallery",
        "tests/modules/reportgen",
        "tests/workflow_api",
        "tests/workflows",
    ),
}

# Source that is known to reach no test, with the reason.
UNTESTED_SOURCES = {
    "src/assetutilities/modules/__init__.py": "re-exports only",
    "src/assetutilities/modules/test_utilities/": "small helper without tests",
}

# A module's source can live under any of these prefixes; the canonical TEST
# home is always tests/modules/<m>/ (we only shard a module that has one).
_MODULE_SRC_RES = (
    re.compile(r"^src/assetutilities/modules/([^/]+)/"),
    re.compile(r"^src/assetutilities/([^/]+)/"),
    re.compile(r"^src/modules/([^/]+)/"),
)
_MODULE_TEST_RE = re.compile(r"^tests/modules/([^/]+)/")
# Catch-alls for test code that no module/contract rule claims, so a change to
# a test never silently maps to ``skip``:
#   * a top-level test file (tests/test_*.py) runs itself (``_root`` shard);
#   * a file under another top-level suite dir (tests/<dir>/...) runs that dir.
_ROOT_TEST_FILE_RE = re.compile(r"^tests/(test_[^/]*\.py|[^/]*_test\.py)$")
_TEST_SUITE_DIR_RE = re.compile(r"^tests/([^/]+)/")


def _is_core(path: str) -> bool:
    return path in CORE_EXACT or path.startswith(CORE_PREFIXES)


def _has_tests(directory: Path) -> bool:
    """True if ``directory`` contains at least one pytest file.

    Keeps non-test support dirs (fixtures/, helpers/, mocks/, _archive/, …) and
    empty module stubs out of the domain matrix so they don't become empty
    shards. A dir that has test files but is otherwise excluded still becomes a
    shard — the CI step treats pytest's "no tests collected" (exit 5) as a pass,
    so such shards are harmless.
    """
    for pattern in ("test_*.py", "*_test.py"):
        if next(directory.rglob(pattern), None) is not None:
            return True
    return False


def _covers(key: str, path: str) -> bool:
    return path.startswith(key) if key.endswith("/") else path == key


def source_targets(path: str, root: Path) -> list[str]:
    """Return the existing suites for a source path: module home, then routes."""
    targets = []
    for rx in _MODULE_SRC_RES:
        match = rx.match(path)
        if match:
            targets.append(f"tests/modules/{match.group(1)}")
            break
    for key, routed in SOURCE_ROUTES.items():
        if _covers(key, path):
            targets.extend(routed)
    return [t for t in dict.fromkeys(targets) if (root / t).is_dir()]


def audit_sources(root: Path) -> list[dict]:
    """Report which suites a change to each source folder or file would run.

    ``status`` is ``core`` (whole tree), ``routed``, ``untested`` (listed in
    UNTESTED_SOURCES with a ``reason``) or ``unreachable``, which is a gap.
    """
    rows: dict[str, dict] = {}
    for file in sorted((root / "src").rglob("*.py")):
        path = file.relative_to(root).as_posix()
        if "__pycache__" in path:
            continue
        parts = path.split("/")
        depth = 4 if path.startswith("src/assetutilities/modules/") else 3
        source = path if len(parts) <= depth else "/".join(parts[:depth]) + "/"
        targets = source_targets(path, root)
        reason = next(
            (why for key, why in UNTESTED_SOURCES.items() if _covers(key, path)), None
        )
        if _is_core(path):
            row = {"source": source, "status": "core", "targets": []}
        elif targets:
            row = {"source": source, "status": "routed", "targets": targets}
        elif reason:
            row = {
                "source": source,
                "status": "untested",
                "targets": [],
                "reason": reason,
            }
        else:
            row = {"source": source, "status": "unreachable", "targets": []}
        # Files of one folder normally agree; a gap in any of them must show.
        if source not in rows or row["status"] == "unreachable":
            rows[source] = row
    return [rows[source] for source in sorted(rows)]


def select(changed: list[str], root: Path) -> dict:
    """Return {scope, xdist, seq} for the given changed files."""
    if any(_is_core(p) for p in changed):
        full = _full_tree(root)
        return {"scope": "full", "xdist": full, "seq": []}

    modules: set[str] = set()
    contracts: set[str] = set()
    root_files: set[str] = set()
    suites: set[str] = set()
    relevant = False

    for p in changed:
        for prefix, target in CONTRACT_PREFIX_ROUTES.items():
            if p.startswith(prefix):
                contracts.add(target)
                relevant = True
        if p in CONTRACT_ROUTES:
            contracts.add(CONTRACT_ROUTES[p])
            relevant = True
            continue
        mt = _MODULE_TEST_RE.match(p)
        if mt:
            if mt.group(1) not in MATRIX_IGNORE_DOMAINS:
                modules.add(mt.group(1))
            relevant = True
            continue
        if _ROOT_TEST_FILE_RE.match(p):
            root_files.add(p)
            relevant = True
            continue
        sd = _TEST_SUITE_DIR_RE.match(p)
        if sd:
            suite = root / "tests" / sd.group(1)
            if sd.group(1) != "__pycache__" and suite.is_dir() and _has_tests(suite):
                suites.add(f"tests/{sd.group(1)}")
                relevant = True
            continue
        for target in source_targets(p, root):
            mt = _MODULE_TEST_RE.match(target + "/")
            if mt:
                modules.add(mt.group(1))
            else:
                suites.add(target)
            relevant = True
        # anything else (reports/, notebooks/, *.md, docs/, scripts/ non-ci,
        # examples/) is not test-relevant.

    xdist = list(ALWAYS_XDIST)
    for mod in sorted(modules):
        xdist.append(f"tests/modules/{mod}")
    xdist.extend(sorted(contracts | suites))
    xdist.extend(sorted(root_files))

    xdist = _existing_unique(xdist, root)
    return {"scope": "modules" if relevant else "skip", "xdist": xdist, "seq": []}


def _existing_unique(targets: list[str], root: Path) -> list[str]:
    """Keep targets that exist (suite dirs, or top-level test files), deduped."""
    seen, out = set(), []
    for t in targets:
        path = root / t
        if t not in seen and (
            path.is_dir() or (path.is_file() and _ROOT_TEST_FILE_RE.match(t))
        ):
            seen.add(t)
            out.append(t)
    return out


def _full_tree(root: Path) -> list[str]:
    """Flat list of every top-level test target (dirs + root test files)."""
    tests = root / "tests"
    out = []
    for child in sorted(tests.iterdir()):
        if child.is_dir() and child.name != "__pycache__":
            out.append(f"tests/{child.name}")
        elif child.is_file() and _ROOT_TEST_FILE_RE.match(f"tests/{child.name}"):
            out.append(f"tests/{child.name}")
    return out


def to_matrix(changed: list[str], root: Path) -> dict:
    """Build a GitHub-Actions matrix of per-domain shards from changed files.

    Each shard is ``{"name", "targets", "mode"}`` (mode is always ``xdist``
    here — assetutilities has no integration/perf split that needs sequential
    running). Fans work out so every domain runs as its own CI job — faster
    wall-clock and per-domain pass/fail isolation.

    * ``scope=full`` -> one shard per ``tests/modules/<domain>`` (with tests),
      one per other top-level ``tests/<dir>`` (with tests), plus a ``_root``
      shard for top-level test files.
    * ``scope=modules`` -> the always-on shard + one shard per touched module +
      one per routed contract.
    * ``scope=skip`` -> just the always-on shard (never empty).
    """
    result = select(changed, root)
    scope = result["scope"]
    shards: list[dict] = []

    if scope == "full":
        modules_dir = root / "tests" / "modules"
        if modules_dir.is_dir():
            for child in sorted(modules_dir.iterdir()):
                if (
                    child.is_dir()
                    and child.name != "__pycache__"
                    and child.name not in MATRIX_IGNORE_DOMAINS
                    and _has_tests(child)
                ):
                    shards.append(
                        {
                            "name": f"modules-{child.name}",
                            "targets": f"tests/modules/{child.name}",
                            "mode": "xdist",
                        }
                    )
        tests = root / "tests"
        root_files: list[str] = []
        for child in sorted(tests.iterdir()):
            if (
                child.is_dir()
                and child.name not in {"modules", "__pycache__"}
                and _has_tests(child)
            ):
                shards.append(
                    {
                        "name": child.name,
                        "targets": f"tests/{child.name}",
                        "mode": "xdist",
                    }
                )
            elif child.is_file() and _ROOT_TEST_FILE_RE.match(f"tests/{child.name}"):
                root_files.append(f"tests/{child.name}")
        if root_files:
            shards.append(
                {"name": "_root", "targets": " ".join(root_files), "mode": "xdist"}
            )
    else:
        # modules / skip: the always-on shard guarantees a non-empty matrix.
        always = _existing_unique(list(ALWAYS_XDIST), root)
        if always:
            shards.append(
                {"name": "_always", "targets": " ".join(always), "mode": "xdist"}
            )
        root_files = []
        for tgt in result["xdist"]:
            if tgt in ALWAYS_XDIST:
                continue  # already in the always-on shard
            if _ROOT_TEST_FILE_RE.match(tgt):
                root_files.append(tgt)  # grouped into one _root shard below
                continue
            name = tgt.replace("tests/modules/", "modules-").replace("tests/", "")
            name = name.replace("/", "-")
            shards.append({"name": name, "targets": tgt, "mode": "xdist"})
        if root_files:
            shards.append(
                {"name": "_root", "targets": " ".join(root_files), "mode": "xdist"}
            )

    return {"scope": scope, "include": shards}


def _read_changed(args) -> list[str]:
    if args.files_from == "-":
        text = sys.stdin.read()
    elif args.files_from:
        text = Path(args.files_from).read_text(encoding="utf-8")
    else:
        return list(args.files)
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="*", help="changed file paths")
    ap.add_argument(
        "--files-from", help="read changed paths from FILE (or - for stdin)"
    )
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument(
        "--emit-matrix",
        action="store_true",
        help="emit a per-domain GitHub Actions matrix (matrix=<json>) instead "
        "of the flat xdist/seq target lists",
    )
    a = ap.parse_args(argv)
    changed = _read_changed(a)
    if a.emit_matrix:
        matrix = to_matrix(changed, Path(a.root))
        print(f"scope={matrix['scope']}")
        print(f"matrix={json.dumps({'include': matrix['include']})}")
        return 0
    result = select(changed, Path(a.root))
    print(f"scope={result['scope']}")
    print(f"xdist_targets={' '.join(result['xdist'])}")
    print(f"seq_targets={' '.join(result['seq'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
