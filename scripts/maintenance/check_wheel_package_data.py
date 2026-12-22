#!/usr/bin/env python3
"""Guard for assetutilities#88: ensure base_configs/**/*.yml ship in the built wheel.

The per-basename engine configs (loaded at runtime via ``pkgutil.get_data`` in
common/ApplicationManager.py) live under ``src/assetutilities/base_configs/``, which is
NOT a Python package. ``setuptools.packages.find`` therefore ignores them, and they vanish
from the wheel unless declared as package-data. When that happens every workflow breaks the
moment assetutilities is installed from a wheel (it only "works" from a source checkout).

This guard builds/inspects the wheel and fails loudly if the config tree is absent, so the
regression cannot silently reappear.

The registered workflows (assetutilities#256) need the same care: setup.py copies the
registry and the examples into the wheel, so that ``run_workflow(id)`` finds them there.

Usage: python scripts/maintenance/check_wheel_package_data.py <dist_dir>
"""

import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DATA = "assetutilities/workflow_api/_data/"


def expected_data() -> dict[str, Path]:
    """Map tracked runtime inputs to their installed paths, excluding local outputs."""
    result = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "src/assetutilities/base_configs",
            "docs/registry/workflows.yaml",
            "examples/workflows",
        ],
        cwd=ROOT,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        capture_output=True,
        check=True,
    )
    expected = {}
    for name in os.fsdecode(result.stdout).split("\0"):
        if name.startswith("src/"):
            if name.endswith((".yml", ".yaml", ".csv")):
                expected[name.removeprefix("src/")] = ROOT / name
        elif name:
            expected[WORKFLOW_DATA + name] = ROOT / name
    return expected


def main(dist_dir: str) -> int:
    wheels = sorted(Path(dist_dir).glob("*.whl"))
    if not wheels:
        print(f"ERROR: no wheel found in {dist_dir!r}", file=sys.stderr)
        return 1
    try:
        expected = expected_data()
        for wheel in wheels:
            if check_wheel(wheel, expected):
                return 1
    except (OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        print(
            f"ERROR: cannot verify package data against the checkout: {exc}",
            file=sys.stderr,
        )
        return 1
    return 0


def check_wheel(wheel: Path, expected: dict[str, Path]) -> int:
    with zipfile.ZipFile(wheel) as z:
        names = set(z.namelist())
        for member, path in expected.items():
            if member not in names or z.read(member) != path.read_bytes():
                print(
                    f"ERROR: {wheel.name} missing or stale resource: {member}",
                    file=sys.stderr,
                )
                return 1
        registry = WORKFLOW_DATA + "docs/registry/workflows.yaml"
        text = z.read(registry).decode("utf-8") if registry in names else ""
    ymls = [
        n
        for n in names
        if n.startswith("assetutilities/base_configs/") and n.endswith(".yml")
    ]
    if not ymls:
        print(
            f"ERROR: {wheel.name} ships 0 base_configs/**/*.yml — package data is missing. "
            f"Check [tool.setuptools.package-data] in pyproject.toml (assetutilities#88).",
            file=sys.stderr,
        )
        return 1
    # One ``input:`` line per workflow; plain text, so that no YAML package is needed.
    inputs = re.findall(r"^ +input: (\S+)\s*$", text, flags=re.MULTILINE)
    missing = [name for name in inputs if WORKFLOW_DATA + name not in names]
    if not inputs or missing:
        print(
            f"ERROR: {wheel.name} cannot run its workflows by id. Missing: "
            f"{missing or registry}. Check setup.py (assetutilities#256).",
            file=sys.stderr,
        )
        return 1
    print(
        f"OK: {wheel.name} ships {len(ymls)} base_configs/**/*.yml files "
        f"and {len(inputs)} workflow examples."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist"))
