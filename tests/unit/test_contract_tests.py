"""Generate real contracts in isolation. Never write into the library or its tests."""

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.reusable import contract_tests as generator

DATA = Path(__file__).parents[1] / "fixtures" / "contract_tests"


def generate(root, command, spec, *extra):
    generator.main([command, str(DATA / spec), "--out", str(root), *map(str, extra)])


def test_generate_and_run_standalone_twice(tmp_path):
    root = tmp_path / "generated"
    jobs = [
        ("mcp", "pressure.yaml"),
        ("mcp", "cost.yaml"),
        ("numeric", "numeric_contracts.yaml"),
        ("promote", "cases.yaml", "--ids", DATA / "ids.txt"),
    ]
    for job in jobs:
        generate(root, *job, "--dry")
    assert not root.exists()
    for job in jobs:
        generate(root, *job)
    files = {p: p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}
    assert len(files) == 8
    for job in jobs:
        generate(root, *job)
    assert files == {p: p.stat().st_mtime_ns for p in files}
    for name in ("pressure", "cost"):
        fixture = root / "tests" / "fixtures" / "mcp" / f"{name}.json"
        assert json.loads(fixture.read_text())["tool"] == name
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "48 passed" in result.stdout


def test_unresolved_ids_together_before_writing(tmp_path, capsys):
    ids = tmp_path / "ids"
    ids.write_text("conv-psi-none-refused\nunknown\npipe-inertia-numpy-int32-millimetres\n")
    with pytest.raises(SystemExit, match="2"):
        generate(tmp_path / "out", "promote", "cases.yaml", "--ids", ids)
    error = capsys.readouterr().err
    assert "unknown" in error and "renamed to pipe-inertia-numpy-int32-synthetic-metres" in error
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "command,spec,old,new",
    [
        ("mcp", "cost.yaml", "tool: cost", "tool: ../escape"),
        ("mcp", "cost.yaml", "basis:", "unverified:"),
        ("mcp", "cost.yaml", "1.0e-12", "-1"),
        ("mcp", "cost.yaml", "200.0", ".nan"),
        ("numeric", "numeric_contracts.yaml", "ValueError", "Exception"),
        ("numeric", "numeric_contracts.yaml", "np.int64", "np.time"),
        ("numeric", "numeric_contracts.yaml", "x: 1", "x: 1, x: 2"),
        ("numeric", "numeric_contracts.yaml", "linear_interp", "linear_interp()"),
        ("promote", "cases.yaml", "uint16}", "badtype}"),
        ("promote", "cases.yaml", "raises: ValueError", "waiver: true"),
        ("promote", "cases.yaml", "or_raises: ValueError", "unexpected: ValueError"),
    ],
)
def test_bad_reviewed_input(tmp_path, command, spec, old, new):
    path = tmp_path / spec
    source = (DATA / spec).read_text()
    assert old in source
    path.write_text(source.replace(old, new))
    extra = ["--ids", DATA / "ids.txt"] if command == "promote" else []
    with pytest.raises(SystemExit, match="2"):
        generate(tmp_path / "out", command, path, *extra)
    assert not (tmp_path / "out").exists()


def test_preflight_protects_existing_fixture_and_symlink(tmp_path):
    root = tmp_path / "out"
    fixture = root / "tests/fixtures/mcp/cost.json"
    fixture.parent.mkdir(parents=True)
    fixture.write_text("reviewed")
    with pytest.raises(SystemExit):
        generate(root, "mcp", "cost.yaml")
    assert fixture.read_text() == "reviewed"
    assert not (root / "src").exists()
    (root / "src").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(SystemExit):
        generate(root, "mcp", "pressure.yaml")
    assert not (tmp_path / "assetutilities").exists()


def test_numeric_checks_exact_exception_and_field(tmp_path, monkeypatch):
    from assetutilities import math_helpers

    generate(tmp_path, "numeric", "numeric_contracts.yaml")
    module = runpy.run_path(str(tmp_path / "tests/test_numeric_contracts.py"))
    row = next(r for r in module["CASES"] if r["id"].endswith("-x-str"))
    for error in (ValueError("x0 must be numeric"), TypeError("x must be numeric")):

        def wrong(**kwargs):
            raise error

        monkeypatch.setattr(math_helpers, "linear_interp", wrong)
        with pytest.raises((AssertionError, TypeError)):
            module["test_contract"](row)


def test_benchmark_keeps_dtype_tolerance_and_reviewed_alternative(tmp_path, monkeypatch):
    from assetutilities import math_helpers
    from assetutilities.calculations import sn_curve

    generate(tmp_path, "promote", "cases.yaml", "--ids", DATA / "ids.txt")
    module = runpy.run_path(str(tmp_path / "tests/test_benchmark_regressions.py"))
    cases = {case["id"]: case for case in module["CASES"]}
    table = cases["interp-table-numpy-uint16-values"]
    assert module["build"](table["kwargs"]["ys"]).dtype.name == "uint16"
    monkeypatch.setattr(math_helpers, "table_interp_1d", lambda **kwargs: 300.000001)
    with pytest.raises(AssertionError):
        module["test_benchmark"](table)

    tiny = cases["sn-tiny-stress-underflow"]

    def refuse(**kwargs):
        raise ValueError(message)

    monkeypatch.setattr(sn_curve, "sn_cycles_to_failure", refuse)
    message = "stress_range too small"
    module["test_benchmark"](tiny)
    message = "max_stress_range too small"
    with pytest.raises(AssertionError):
        module["test_benchmark"](tiny)
    monkeypatch.setattr(math_helpers, "table_interp_1d", refuse)
    with pytest.raises(ValueError, match="max_stress_range"):
        module["test_benchmark"](table)


def test_missing_input_and_missing_callable(tmp_path, capsys):
    spec = tmp_path / "tool.yaml"
    with pytest.raises(SystemExit, match="2"):
        generate(tmp_path, "mcp", spec)
    assert "missing specification" in capsys.readouterr().err
    spec.write_text((DATA / "cost.yaml").read_text().replace("net_present_value", "missing_call"))
    with pytest.raises(SystemExit, match="2"):
        generate(tmp_path, "mcp", spec)
    assert "missing_call" in capsys.readouterr().err
    assert not (tmp_path / "src").exists()
