"""File edits must preserve inputs and unrelated results."""

import pytest

from assetutilities.common.data import AttributeDict
from assetutilities.common.file_edit_concatenate import FileConcatenate
from assetutilities.common.file_edit_split import FileSplit
from assetutilities.common.file_management import FileManagement


def test_concatenate_into_input(tmp_path):
    first, last = tmp_path / "a.dat", tmp_path / "b.dat"
    first.write_text("LOAD=50\n")
    last.write_text("END\n")
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}}
    FileConcatenate().concatenate_one_set(cfg, [first, last], first)
    assert first.read_text() == "LOAD=50\nEND\n"


def test_missing_input_preserves_destination(tmp_path):
    first, dest = tmp_path / "a.dat", tmp_path / "out.dat"
    first.write_text("LOAD=50\n")
    dest.write_text("LOAD=300\n")
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}}
    with pytest.raises(FileNotFoundError):
        FileConcatenate().concatenate_one_set(cfg, [first, "missing.dat"], dest)
    assert dest.read_text() == "LOAD=300\n"
    assert set(tmp_path.iterdir()) == {first, dest}


@pytest.mark.parametrize("labels", [
    [["light", "heavy"], ["N", "S", "E"]],
    [["", "storm"], ["", "storm"]],
], ids=["wrong-dimension", "duplicate-name"])
def test_invalid_cases_write_nothing(tmp_path, labels):
    for name in ("50", "200", "N", "S"):
        (tmp_path / name).write_text(name + "\n")
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": [{
            "output_basename": "case",
            "input_files": [["50", "200"], ["N", "S"]],
            "input_file_labels": labels,
        }],
    }
    with pytest.raises(ValueError):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert not list(tmp_path.glob("case*"))


def split_config(root, extensions, start=1, end=1):
    return AttributeDict(
        Analysis={"analysis_root_folder": root, "file_management_output_directory": root},
        file_management={
            "flag": True,
            "input_directory": None,
            "output_directory": "results",
            "filename": {"extension": extensions},
            "files": {"files_in_current_directory": {"file_extensions": extensions}},
            "input_files": {ext: [root / f"unit.{ext}"] for ext in extensions},
        },
        split_settings=[{
            "start": {"line_number": start},
            "end": {"line_number": end},
            "file_suffix": "part.deck",
        }],
    )


@pytest.mark.parametrize("start,end", [(1, -1), (3, 2), (0, 1), (2, 5), (1.5, 3), (True, 1)])
def test_invalid_split_preserves_output(tmp_path, start, end):
    (tmp_path / "unit.dat").write_text("BEGIN\nLOAD=50\nLOAD=200\nEND\n")
    dest = tmp_path / "unit_part.deck"
    dest.write_text("LOAD=300\n")
    with pytest.raises(ValueError):
        FileSplit().router(split_config(tmp_path, ["dat"], start, end))
    assert dest.read_text() == "LOAD=300\n"


def test_same_stem_rejected_before_split(tmp_path):
    (tmp_path / "unit.dat").write_text("LOAD=50\n")
    (tmp_path / "unit.inp").write_text("LOAD=200\n")
    with pytest.raises(ValueError, match="unit_part.deck"):
        FileSplit().router(split_config(tmp_path, ["dat", "inp"]))
    assert not (tmp_path / "unit_part.deck").exists()


def test_relative_output_stays_in_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "project"
    root.mkdir()
    (root / "unit.dat").write_text("LOAD=200\n")
    other = tmp_path / "results" / "unit_part.deck"
    other.parent.mkdir()
    other.write_text("LOAD=70\n")
    cfg = FileManagement().router(split_config(root, ["dat"]))
    FileSplit().router(cfg)
    assert other.read_text() == "LOAD=70\n"
    assert (root / "results" / other.name).read_text().strip() == "LOAD=200"
