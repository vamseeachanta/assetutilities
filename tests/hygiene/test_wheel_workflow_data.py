# ABOUTME: The build ships the registry and the example inputs, without old results (#256).
# ABOUTME: Covers the file selection of setup.py and the wheel check of the PR gate.

import runpy
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "scripts/maintenance/check_wheel_package_data.py"


@pytest.fixture
def project(tmp_path):
    """The committed registry and examples, plus results of an earlier run."""
    folder = tmp_path / "project"
    listed = subprocess.run(
        ["git", "ls-files", "docs/registry/workflows.yaml", "examples/workflows"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\n")
    for name in filter(None, listed):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, folder / name)
    committed = sorted(filter(None, listed))
    for name in (
        "csv_utilities/results/sample_summary.yml",
        "zip_utilities/zip/caseA.zip",
        "word_utilities/data/sample_table.docx",
        "file_edit/combined_doc.dat",
    ):
        path = folder / "examples/workflows" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("old")
    return folder, committed


def test_build_takes_the_committed_files_only(project):
    folder, committed = project
    selected = runpy.run_path(str(ROOT / "setup.py"))["workflow_files"](folder)
    assert sorted(selected) == committed


def make_wheel(project, path, *, absent=None, stale=None):
    folder, committed = project
    with zipfile.ZipFile(path, "w") as wheel:
        for config in (ROOT / "src/assetutilities/base_configs").rglob("*"):
            member = config.relative_to(ROOT / "src").as_posix()
            if config.suffix in {".yml", ".yaml", ".csv"} and member != absent:
                wheel.write(config, member)
        for name in committed:
            if name != absent:
                data = b"outdated" if name == stale else (folder / name).read_bytes()
                wheel.writestr(f"assetutilities/workflow_api/_data/{name}", data)


def check_wheels(folder):
    return subprocess.run(
        [sys.executable, str(CHECK), str(folder)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "absent",
    [
        None,
        "docs/registry/workflows.yaml",
        "input",
        "assetutilities/base_configs/modules/web_scraping/web_scraping.yml",
        "examples/workflows/csv_utilities/data/sample_latin1.csv",
    ],
)
def test_gate_refuses_a_wheel_without_the_workflow_data(project, tmp_path, absent):
    folder, _ = project
    rows = yaml.safe_load((folder / "docs/registry/workflows.yaml").read_text("utf-8"))
    if absent == "input":
        absent = rows["workflows"][0]["input"]
    make_wheel(project, tmp_path / "package.whl", absent=absent)
    result = check_wheels(tmp_path)
    if absent is None:
        assert result.returncode == 0, result.stderr
        assert f"{len(rows['workflows'])} workflow examples" in result.stdout
    else:
        assert result.returncode == 1
        assert absent in result.stderr


def test_gate_checks_every_wheel_and_rejects_stale_data(project, tmp_path):
    resource = "examples/workflows/file_management/input.yml"
    make_wheel(project, tmp_path / "a-broken.whl", stale=resource)
    make_wheel(project, tmp_path / "z-good.whl")
    result = check_wheels(tmp_path)
    assert result.returncode == 1
    assert "a-broken.whl" in result.stderr
    assert resource in result.stderr
