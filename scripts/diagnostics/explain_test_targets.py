#!/usr/bin/env python3
# ABOUTME: Explain aggregate and per-path CI test selections without running tests.
# ABOUTME: Reuse the real selector while inspecting an optional selection root.

"""Explain test-target selection as deterministic JSON.

Usage::

    python scripts/diagnostics/explain_test_targets.py --root . docs/guide.md
    python scripts/diagnostics/explain_test_targets.py src/assetutilities/cli/run.py
    python scripts/diagnostics/explain_test_targets.py --audit

``selection`` contains the aggregate selector result. ``paths`` preserves input
order (including duplicates), with a reason and independent ``selection`` for
each changed path. A source-without-test-home reason exposes the current skip
behavior. ``--audit`` takes no paths: it lists every source folder with the suites
a change there would run, and exits 1 if a folder reaches no test and is not
listed as untested in the selector.
Only the standard library and the existing selector are used. No tests or Git
commands run, and no files are written.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import runpy

# This script is in scripts/diagnostics, two levels below the repository root.
REPO_ROOT = Path(__file__).resolve().parents[2]
SELECTOR = REPO_ROOT / "scripts/ci/select_test_targets.py"


def _reason(path: str, scope: str, selector: dict) -> str:
    """Classify a path using the selector's own predicates in precedence order."""
    if scope == "full":
        return "core"
    if path in selector["CONTRACT_ROUTES"] or path.startswith(
        tuple(selector["CONTRACT_PREFIX_ROUTES"])
    ):
        return "contract"
    if selector["_MODULE_TEST_RE"].match(path):
        return "module-test"
    if selector["_ROOT_TEST_FILE_RE"].match(path):
        return "root-test"
    # An existing suite can be selected even if it adds no extra targets.
    if scope == "modules":
        if selector["_TEST_SUITE_DIR_RE"].match(path):
            return "test-suite"
        return "source-with-test-home"
    if any(pattern.match(path) for pattern in selector["_MODULE_SRC_RES"]) or any(
        selector["_covers"](key, path) for key in selector["SOURCE_ROUTES"]
    ):
        return "source-without-test-home"
    return "unclassified"


def explain(changed: list[str], root: Path) -> dict:
    """Return aggregate and per-path selections without altering selector policy."""
    # run_path reads the actual .py script without writing import bytecode.
    # The selection root must never determine which Python code is executed.
    selector = runpy.run_path(str(SELECTOR))
    select = selector["select"]
    rows = []
    for path in changed:
        selection = select([path], root)
        rows.append(
            {
                "path": path,
                "reason": _reason(path, selection["scope"], selector),
                "selection": selection,
            }
        )
    return {"selection": select(changed, root), "paths": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="selection filesystem root (the selector is always loaded beside this script)",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        help="list the suites each source folder reaches; exit 1 on a gap",
    )
    parser.add_argument("paths", nargs="*", help="repo-relative changed paths")
    args = parser.parse_args(argv)
    if args.audit == bool(args.paths):
        parser.error("changed paths are required, or --audit without paths")
    if not args.root.is_dir():
        parser.error("--root must be an existing directory")
    if args.audit:
        if not (args.root / "src").is_dir():
            parser.error("--audit requires a src directory under --root")
        rows = runpy.run_path(str(SELECTOR))["audit_sources"](args.root)
        print(json.dumps(rows, indent=2, sort_keys=True))
        return int(any(row["status"] == "unreachable" for row in rows))
    if not (args.root / "tests").is_dir():
        parser.error("--root requires a tests directory")
    print(json.dumps(explain(args.paths, args.root), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
