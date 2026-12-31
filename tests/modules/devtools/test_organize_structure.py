"""File safety and accurate previews for the structure organizer."""

import io
import os
import shutil
import sys
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

import numpy as np
import pytest

from assetutilities.devtools import ProjectOrganizer, main, organize_repository

DOCUMENTS = ("MODULE_STRUCTURE.md", ".agent-os/instructions/structure-rules.md")


@pytest.fixture
def project(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n')
    return tmp_path


def test_keep_custom_documents_unless_forced(project):
    index = project / "MODULE_STRUCTURE.md"
    rules = project / ".agent-os/instructions/structure-rules.md"
    rules.parent.mkdir(parents=True)
    for path in (index, rules):
        path.write_bytes(b"custom")

    report = organize_repository(project)
    assert report["success"]
    assert index.read_bytes() == rules.read_bytes() == b"custom"
    assert len(report["warnings"]) == 2

    assert organize_repository(project, force=True)["success"]
    assert "demo Module Structure" in index.read_text(encoding="utf-8")
    assert "Module Structure Rules" in rules.read_text(encoding="utf-8")


@pytest.mark.parametrize("document", DOCUMENTS)
@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("force", [False, True])
def test_document_directory_fails_report_and_cli(
    project, monkeypatch, document, dry_run, force
):
    path = project / document
    path.mkdir(parents=True)
    marker = path / "keep"
    marker.write_bytes(b"custom")

    report = organize_repository(project, dry_run=dry_run, force=force)
    assert not report["success"]
    assert report["errors"] == [f"Expected a document, found a directory: {path}"]
    argv = ["devtools", "organize-structure", "--target-dir", str(project)]
    if dry_run:
        argv.append("--dry-run")
    if force:
        argv.append("--force")
    monkeypatch.setattr(sys, "argv", argv)
    assert main() == 1
    assert marker.read_bytes() == b"custom"
    if dry_run:
        assert not (project / "src").exists()


@pytest.mark.parametrize("document", DOCUMENTS)
@pytest.mark.parametrize("directory", [False, True], ids=["file", "directory"])
def test_destination_created_at_publication(project, monkeypatch, document, directory):
    path = project / document

    def publish(operation, source, destination, *args, **kwargs):
        if Path(destination) == path:
            if directory:
                path.mkdir()
            else:
                with path.open("xb") as stream:
                    stream.write(b"custom")
        return operation(source, destination, *args, **kwargs)

    # Insert the other writer at the last instant before the real system call.
    for operation in ("replace", "link"):
        monkeypatch.setattr(os, operation, partial(publish, getattr(os, operation)))

    report = organize_repository(project)
    if directory:
        assert path.is_dir()
        assert not report["success"]
        assert report["errors"] == [f"Expected a document, found a directory: {path}"]
    else:
        assert path.read_bytes() == b"custom"
        assert report["success"]
        assert report["warnings"] == [f"Target exists, skipping: {path}"]
        assert document not in report["directories_created"]


def test_link_failure_never_falls_back_to_replacement(project, monkeypatch):
    def unsupported(*args, **kwargs):
        raise OSError("hard links unavailable")

    monkeypatch.setattr(os, "link", unsupported)
    report = organize_repository(project)
    assert not report["success"]
    assert report["errors"] == ["hard links unavailable"]
    assert not (project / "MODULE_STRUCTURE.md").exists()


@pytest.mark.parametrize("field", ["path", "content"])
@pytest.mark.parametrize("invalid", [
    True, np.bool_(False), np.ma.masked, np.nan, None, np.int64(1), np.uint32(2),
    timedelta(days=1), np.timedelta64(1, "ns"), datetime(2020, 1, 1),
    np.datetime64("2020-01-01"), 1j, np.array([np.nan, np.nan]),
    "  ", "bad\x00text", "\ud800",
])
def test_preview_refuses_invalid_document_input(project, field, invalid):
    inputs = {"path": project / "MODULE_STRUCTURE.md", "content": "# Demo"}
    if field == "path" and isinstance(invalid, str):
        invalid = project / invalid
    inputs[field] = invalid
    with pytest.raises(ValueError):
        ProjectOrganizer(project, dry_run=True)._write_document(**inputs)


@pytest.mark.parametrize("options", [{"force": "false"}, {"dry_run": None}])
def test_non_boolean_flags_refused_before_writes(project, options):
    source = project / "helper.py"
    source.write_bytes(b"x=1")
    target = project / "src/demo/utils/helper.py"
    if "force" in options:
        target.parent.mkdir(parents=True)
        target.write_bytes(b"x=2")

    with pytest.raises(ValueError, match=next(iter(options))):
        organize_repository(project, **options)
    assert source.read_bytes() == b"x=1"
    if "force" in options:
        assert target.read_bytes() == b"x=2"
    assert not (project / "tests").exists()


@pytest.mark.parametrize("path", ["", "   "])
def test_blank_path_never_organizes_cwd(project, monkeypatch, path):
    monkeypatch.chdir(project)
    (project / "helper.py").touch()
    with pytest.raises(ValueError, match="path"):
        organize_repository(path)
    assert sorted(p.name for p in project.iterdir()) == ["helper.py", "pyproject.toml"]


def test_failed_move_fails_report_and_cli(project, monkeypatch):
    def locked(*args):
        raise PermissionError("file in use")

    source = project / "helper.py"
    source.touch()
    monkeypatch.setattr(shutil, "move", locked)
    report = organize_repository(project)
    assert not report["success"]
    assert len(report["errors"]) == 1 and "file in use" in report["errors"][0]
    assert not report["files_moved"] and source.exists()
    monkeypatch.setattr(sys, "argv", ["devtools", "organize-structure", "--target-dir", str(project)])
    assert main() == 1


@pytest.fixture
def cp1252_default(monkeypatch):
    # Simulate pathlib's locale-dependent default on a non-UTF-8 system.
    monkeypatch.setattr(io, "text_encoding", lambda encoding, *args: encoding or "cp1252")


def test_forced_index_uses_utf8(project, cp1252_default):
    index = project / "MODULE_STRUCTURE.md"
    index.write_bytes(b"custom index")
    assert organize_repository(project, force=True)["success"]
    assert "├── src/" in index.read_text(encoding="utf-8")


def test_failed_replacement_preserves_index(project, monkeypatch):
    def locked(*args):
        raise PermissionError("file in use")

    index = project / "MODULE_STRUCTURE.md"
    index.write_bytes(b"custom index")
    monkeypatch.setattr(os, "replace", locked)
    assert not organize_repository(project, force=True)["success"]
    assert index.read_bytes() == b"custom index"


def test_setup_source_encoding(tmp_path, cp1252_default):
    (tmp_path / "setup.py").write_text('# “demo”\nsetup(name="demo")\n', encoding="utf-8")
    assert ProjectOrganizer(tmp_path).package_name == "demo"


def test_named_project_gets_all_leaf_directories(project):
    leaves = {
        "src/demo": "cli core utils devtools modules",
        "tests": "unit integration fixtures",
        "docs": "api guides examples",
        "scripts": "dev deployment maintenance",
        ".agent-os": "commands specs product instructions",
    }
    assert organize_repository(project)["success"]
    for parent, names in leaves.items():
        for name in names.split():
            assert (project / parent / name).is_dir()


@pytest.mark.parametrize("blocker", ["tests", "tests/unit"])
def test_blocked_destination_fails_preview_and_execution(project, blocker):
    (project / "test_load.py").touch()
    path = project / blocker
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"obstacle")
    for dry_run in (True, False):
        report = organize_repository(project, dry_run=dry_run)
        assert not report["success"] and report["errors"]
        assert not report["files_moved"]
        assert (project / "test_load.py").exists()
        assert path.read_bytes() == b"obstacle"
        if dry_run:
            assert not (project / "src").exists()
