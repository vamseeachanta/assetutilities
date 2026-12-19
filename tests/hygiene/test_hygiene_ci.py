"""Keep tracked-text regression tests in the unconditional CI gates."""

import subprocess
import sys
from pathlib import Path

import yaml


def test_hygiene_tests_run_in_gates() -> None:
    """The selector adds this suite to every run of the unconditional test step."""
    root = Path(__file__).resolve().parents[2]
    with (root / ".github/workflows/tests.yml").open(
        encoding="utf-8", newline="\n"
    ) as stream:
        workflow = yaml.safe_load(stream)
    steps = workflow["jobs"]["gates"]["steps"]
    assert "if" not in workflow["jobs"]["gates"]
    for command in ("scripts/ci/select_test_targets.py", "-m pytest $TARGETS"):
        matching = [step for step in steps if command in step.get("run", "")]
        assert len(matching) == 1, command
        assert "if" not in matching[0]
        assert not matching[0].get("continue-on-error", False)

    for changed in ("LICENSE", "src/assetutilities/devtools/cli.py", "pyproject.toml"):
        result = subprocess.run(
            [sys.executable, str(root / "scripts/ci/select_test_targets.py"), changed],
            capture_output=True,
            check=True,
            text=True,
        )
        lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
        assert "tests/hygiene" in lines["xdist_targets"].split(), changed
