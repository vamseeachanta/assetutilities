# ABOUTME: The build ships the registry and the example inputs, without old results (#256).
# ABOUTME: Covers the file selection of setup.py and the wheel check of the PR gate.

import io
import runpy
import shutil
import subprocess
import sys
import tarfile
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


@pytest.mark.parametrize(
    "extra",
    [
        "assetutilities/workflow_api/_data/examples/workflows/file_edit/results/output.csv",
        "assetutilities/base_configs/local.yaml",
    ],
)
def test_gate_refuses_untracked_wheel_resources(project, tmp_path, extra):
    wheel = tmp_path / "package.whl"
    make_wheel(project, wheel)
    with zipfile.ZipFile(wheel, "a") as archive:
        archive.writestr(extra, b"local data")
    result = check_wheels(tmp_path)
    assert result.returncode == 1
    assert "unexpected" in result.stderr and "local data" not in result.stderr


@pytest.mark.parametrize(
    "fault", [None, "missing", "changed", "extra", "duplicate", "link"]
)
def test_gate_checks_source_archive_before_release(project, tmp_path, fault):
    folder, committed = project
    make_wheel(project, tmp_path / "package.whl")
    resources = {name: folder / name for name in committed}
    for config in (ROOT / "src/assetutilities/base_configs").rglob("*.yml"):
        resources[config.relative_to(ROOT).as_posix()] = config
    target = "examples/workflows/file_management/input.yml"
    with tarfile.open(tmp_path / "package.tar.gz", "w:gz") as archive:
        for name, path in resources.items():
            if name == target and fault in {"missing", "changed", "link"}:
                continue
            archive.add(path, f"package/{name}")
        if fault == "duplicate":
            archive.add(resources[target], f"package/{target}")
        if fault == "link":
            item = tarfile.TarInfo(f"package/{target}")
            item.type = tarfile.SYMTYPE
            item.linkname = "another.yml"
            archive.addfile(item)
        if fault in {"extra", "changed"}:
            name = target if fault == "changed" else "examples/workflows/extra.txt"
            item = tarfile.TarInfo(f"package/{name}")
            item.size = 3
            archive.addfile(item, io.BytesIO(b"old"))
    result = check_wheels(tmp_path)
    if fault is None:
        assert result.returncode == 0, result.stderr
        assert "package.tar.gz" in result.stdout
    else:
        assert result.returncode == 1
        assert "package.tar.gz" in result.stderr
        assert "Traceback" not in result.stderr


def test_gate_refuses_shadowed_wheel_input(project, tmp_path):
    wheel = tmp_path / "package.whl"
    make_wheel(project, wheel)
    member = "assetutilities/workflow_api/_data/docs/registry/workflows.yaml"
    with zipfile.ZipFile(wheel, "a") as archive:
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr(member, archive.read(member))
    result = check_wheels(tmp_path)
    assert result.returncode == 1
    assert "repeated" in result.stderr
