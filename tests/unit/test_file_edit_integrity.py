"""File edits must preserve inputs and unrelated results."""

import os
from datetime import datetime, timedelta
from stat import S_IMODE

import numpy as np
import pytest

from assetutilities.common.data import AttributeDict
from assetutilities.common.file_edit_concatenate import FileConcatenate
from assetutilities.common.file_edit_split import FileSplit
from assetutilities.common.file_management import FileManagement


INVALID_SCALARS = [
    False, np.bool_(True), np.ma.masked, np.nan, np.inf, None,
    timedelta(days=1), np.timedelta64(1, "ns"),
    datetime(2020, 1, 1), np.datetime64("2020-01-01"), 1 + 0j,
]


def test_concatenate_into_input(tmp_path):
    first, last = tmp_path / "a.dat", tmp_path / "b.dat"
    first.write_text("LOAD=50\n")
    last.write_text("END\n")
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}}
    FileConcatenate().concatenate_one_set(cfg, [first, last], first)
    assert first.read_text() == "LOAD=50\nEND\n"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
@pytest.mark.parametrize("existing_mode", [None, 0o640])
def test_concatenation_preserves_permissions(tmp_path, existing_mode):
    source, dest = tmp_path / "part.dat", tmp_path / "out.dat"
    source.write_text("LOAD=50\n")
    if existing_mode is not None:
        dest.touch()
        dest.chmod(existing_mode)
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}}
    previous = os.umask(0o002)
    try:
        FileConcatenate().concatenate_one_set(cfg, [source], dest)
    finally:
        os.umask(previous)
    assert S_IMODE(dest.stat().st_mode) == (existing_mode or 0o664)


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


@pytest.mark.parametrize("label", [0, np.int32(0), *INVALID_SCALARS, " ", "x/y"])
def test_invalid_label_preserves_unlabelled_case(tmp_path, label):
    (tmp_path / "part.deck").write_text("LOAD=50\n")
    destination = tmp_path / "case.dat"
    destination.write_text("LOAD=300\n")
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": [{
            "output_basename": "case",
            "input_files": [["part.deck", "part.deck"]],
            "input_file_labels": [["first", label]],
        }],
    }
    with pytest.raises(ValueError, match="input_file_labels"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert destination.read_text() == "LOAD=300\n"
    assert not (tmp_path / "case_first.dat").exists()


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


@pytest.mark.parametrize("side,shift", [("start", -1), ("end", 1)])
def test_integral_keyword_transform(tmp_path, side, shift):
    (tmp_path / "unit.dat").write_text("A\nB\nC\n")
    cfg = split_config(tmp_path, ["dat"], np.int32(1), np.int32(3))
    cfg["split_settings"][0][side] = {
        "line_number": None,
        "key_words": ["B"],
        "transform": {"scale": 1.0, "shift": shift},
    }
    FileSplit().router(cfg)
    assert (tmp_path / "unit_part.deck").read_text().splitlines() == ["A", "B", "C"]


def test_integral_transform_keeps_integer_precision(tmp_path):
    path = tmp_path / "unit.dat"
    path.write_text("A\nB\nC\n")
    # Line 2 times (2**53 + 1), minus 2**54, lands exactly on line 2.
    settings = {
        "key_words": ["B"],
        "transform": {"scale": np.int64(2**53 + 1), "shift": -(2**54)},
    }
    assert FileSplit().get_line_number_by_settings(settings, path) == 2


@pytest.mark.parametrize("field", ["line_number", "scale", "shift"])
@pytest.mark.parametrize("bad", [*INVALID_SCALARS, "bad"])
def test_invalid_split_number_names_field(tmp_path, field, bad):
    (tmp_path / "unit.dat").write_text("A\nB\nC\n")
    cfg = split_config(tmp_path, ["dat"], bad, 3)
    if field != "line_number":
        cfg["split_settings"][0]["start"] = {
            "key_words": ["B"],
            "transform": {"scale": 1, "shift": 0, field: bad},
        }
    with pytest.raises(ValueError, match=field):
        FileSplit().router(cfg)
    assert not (tmp_path / "unit_part.deck").exists()


def test_fractional_keyword_result_is_not_truncated(tmp_path):
    (tmp_path / "unit.dat").write_text("A\nB\nC\n")
    cfg = split_config(tmp_path, ["dat"], 1, 3)
    cfg["split_settings"][0]["start"] = {
        "key_words": ["B"],
        "transform": {"scale": 0.75, "shift": 0},
    }
    with pytest.raises(ValueError, match="line_number"):
        FileSplit().router(cfg)
    assert not (tmp_path / "unit_part.deck").exists()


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


@pytest.mark.parametrize("groups", [[], [[]]])
def test_empty_case_rejected_before_other_cases(tmp_path, groups):
    destination = tmp_path / "case.dat"
    destination.write_text("LOAD=300\n")
    (tmp_path / "part.deck").write_text("LOAD=50\n")
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": [
            {"output_basename": "first", "input_files": [["part.deck"]],
             "input_file_labels": [[""]]},
            {"output_basename": "case", "input_files": groups, "input_file_labels": groups},
        ],
    }
    with pytest.raises(ValueError, match="input_files"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert destination.read_text() == "LOAD=300\n"
    assert not (tmp_path / "first.dat").exists()


@pytest.mark.parametrize("files", [[], (), *[[v] for v in INVALID_SCALARS], [" "]])
def test_invalid_input_set_preserves_output(tmp_path, files):
    dest = tmp_path / "case.dat"
    dest.write_text("LOAD=300\n")
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}}
    with pytest.raises(ValueError, match="input_files"):
        FileConcatenate().concatenate_one_set(cfg, files, dest)
    assert dest.read_text() == "LOAD=300\n"
    assert set(tmp_path.iterdir()) == {dest}


@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_split_destination_cannot_replace_input(tmp_path, alias):
    first = tmp_path / "unit.dat"
    first.write_text("A\nB\nC\n")
    other = tmp_path / "unit_part.dat"
    other.write_text("LOAD=300\n")
    cfg = split_config(tmp_path, ["dat"])
    cfg.file_management["output_directory"] = "."
    cfg["split_settings"][0]["file_suffix"] = "part.dat"
    if alias != "direct":
        dest = tmp_path / "unit_part.deck"
        if alias == "symlink":
            dest.symlink_to(other)
        else:
            dest.hardlink_to(other)
        cfg["split_settings"][0]["file_suffix"] = "part.deck"
    cfg = FileManagement().router(cfg)
    with pytest.raises(ValueError, match="input"):
        FileSplit().router(cfg)
    assert first.read_text() == "A\nB\nC\n"
    assert other.read_text() == "LOAD=300\n"
    assert not list(tmp_path.glob("unit_part_part.*"))


@pytest.mark.parametrize("groups", [None, np.nan, [None], "a", ["a"]])
def test_malformed_case_groups(tmp_path, groups):
    (tmp_path / "a").write_text("A\n")
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": [{
            "output_basename": "case",
            "input_files": groups,
            "input_file_labels": [[""]],
        }],
    }
    with pytest.raises(ValueError, match="input_files"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert not (tmp_path / "case.dat").exists()


@pytest.mark.parametrize("suffix", [*INVALID_SCALARS, " ", "part/other", "part\x00"])
def test_invalid_split_suffix(tmp_path, suffix):
    (tmp_path / "unit.dat").write_text("A\n")
    cfg = split_config(tmp_path, ["dat"])
    cfg["split_settings"][0]["file_suffix"] = suffix
    with pytest.raises(ValueError, match="file_suffix"):
        FileSplit().router(cfg)


@pytest.mark.parametrize("bad", [*INVALID_SCALARS, " "])
def test_invalid_concatenation_destination(tmp_path, monkeypatch, bad):
    monkeypatch.chdir(tmp_path)
    part = tmp_path / "part.dat"
    part.write_text("A\n")
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}}
    with pytest.raises(ValueError, match="output_filename_path"):
        FileConcatenate().concatenate_one_set(cfg, [part], bad)
    assert set(tmp_path.iterdir()) == {part}


def test_empty_case_list(tmp_path):
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}, "input": []}
    with pytest.raises(ValueError, match="case definition"):
        FileConcatenate().concatenate_files_2d_array(cfg)


@pytest.mark.parametrize("bad", [*INVALID_SCALARS, np.int32(1), "broken"])
def test_invalid_case_definition(tmp_path, bad):
    cfg = {"Analysis": {"analysis_root_folder": tmp_path}, "input": [bad]}
    with pytest.raises(ValueError, match="case definition"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    with pytest.raises(ValueError, match="configuration"):
        FileConcatenate().concatenate_files_2d_array(bad)


@pytest.mark.parametrize("layout", ["same-group", "later-group", "earlier-group", "symlink"])
def test_case_cannot_replace_another_cases_input(tmp_path, layout):
    new = tmp_path / "new.dat"
    new.write_text("LOAD=50\n")
    original = tmp_path / "case_a.dat"
    original.write_text("LOAD=300\n")
    source = original
    if layout == "symlink":
        source = tmp_path / "alias.dat"
        source.symlink_to(original)
    cases = [{
        "output_basename": "case",
        "input_files": [[new.name, source.name]],
        "input_file_labels": [["a", "b"]],
    }]
    if layout in ("earlier-group", "later-group"):
        cases = [
            {"output_basename": "case", "input_files": [[path]], "input_file_labels": [[label]]}
            for path, label in ((new, "a"), (original, "b"))
        ]
        if layout == "earlier-group":
            cases.reverse()
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": cases,
    }
    with pytest.raises(ValueError, match="input"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert original.read_text() == "LOAD=300\n"
    assert not (tmp_path / "case_b.dat").exists()


def test_hardlinked_split_outputs_rejected_before_writing(tmp_path):
    (tmp_path / "unit.dat").write_text("A\nB\nC\n")
    first, last = tmp_path / "unit_first.deck", tmp_path / "unit_last.deck"
    first.write_text("preserve\n")
    last.hardlink_to(first)
    cfg = split_config(tmp_path, ["dat"])
    cfg["split_settings"] = [
        {"start": {"line_number": line}, "end": {"line_number": line}, "file_suffix": suffix}
        for line, suffix in [(2, "other.deck"), (1, "first.deck"), (3, "last.deck")]
    ]
    with pytest.raises(ValueError, match="Duplicate split output"):
        FileSplit().router(cfg)
    assert first.read_text() == last.read_text() == "preserve\n"
    assert not (tmp_path / "unit_other.deck").exists()


@pytest.mark.parametrize("bad", [*INVALID_SCALARS, np.int32(1), " ", "bad\x00path"])
def test_invalid_case_paths_rejected_before_writing(tmp_path, bad):
    (tmp_path / "new.dat").write_text("LOAD=50\n")
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": [{
            "output_basename": "case", "input_files": [["new.dat", bad]],
            "input_file_labels": [["a", "b"]],
        }],
    }
    with pytest.raises(ValueError, match="input_files"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert not (tmp_path / "case_a.dat").exists()


@pytest.mark.parametrize("field", ["input_files", "file_management_output_directory"])
@pytest.mark.parametrize("bad", [*INVALID_SCALARS, np.int32(1), " ", "bad\x00path"])
def test_invalid_split_paths(tmp_path, field, bad):
    (tmp_path / "unit.dat").write_text("A\n")
    cfg = split_config(tmp_path, ["dat"])
    if field == "input_files":
        cfg.file_management[field]["dat"] = [bad]
    else:
        cfg["Analysis"][field] = bad
    with pytest.raises(ValueError, match=field):
        FileSplit().router(cfg)


@pytest.mark.parametrize("field", [
    "analysis_root_folder", "file_name", "output_dir", "output_basename", "file_extension",
])
@pytest.mark.parametrize("bad", [*INVALID_SCALARS, np.int32(1), " ", "bad\x00path"])
def test_invalid_case_output_settings(tmp_path, monkeypatch, field, bad):
    monkeypatch.chdir(tmp_path)
    part = tmp_path / "part.dat"
    part.write_text("A\n")
    analysis = {"analysis_root_folder": tmp_path, "file_name": "run"}
    case = {
        "output_basename": "case", "input_files": [[part]], "input_file_labels": [["a"]],
    }
    if field == "analysis_root_folder":
        case["output_dir"] = "results"
    (analysis if field in analysis else case)[field] = bad
    with pytest.raises(ValueError, match=field):
        FileConcatenate().concatenate_files_2d_array({"Analysis": analysis, "input": [case]})
    assert set(tmp_path.iterdir()) == {part}


def test_single_case_can_replace_its_own_input(tmp_path):
    source = tmp_path / "case_0.dat"
    source.write_text("LOAD=50\n")
    (tmp_path / "end.dat").write_text("END\n")
    cfg = {
        "Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
        "input": [{
            "output_basename": "case",
            "input_files": [[source.name], ["end.dat"]],
            "input_file_labels": [["0"], [""]],
        }],
    }
    FileConcatenate().concatenate_files_2d_array(cfg)
    assert source.read_text() == "LOAD=50\nEND\n"


def test_empty_keyword_range_cannot_replace_split(tmp_path):
    (tmp_path / "unit.dat").write_text("STOP\n10\n20\n30\n")
    output = tmp_path / "unit_part.deck"
    output.write_text("preserve\n")
    cfg = split_config(tmp_path, ["dat"])
    cfg["split_settings"][0]["end"] = {
        "key_words": ["STOP"], "transform": {"scale": 1, "shift": -2},
    }
    with pytest.raises(ValueError, match="empty"):
        FileSplit().router(cfg)
    assert output.read_text() == "preserve\n"


@pytest.mark.parametrize("ending", [" ", "."])
def test_windows_split_aliases_preserve_outputs(tmp_path, ending):
    source = tmp_path / "unit.dat"
    source.write_text("LOAD=300\nB\nLOAD=50\n")
    cfg = split_config(tmp_path, ["dat"])
    cfg["split_settings"] = [
        {"start": {"line_number": line}, "end": {"line_number": line}, "file_suffix": suffix}
        for line, suffix in [(1, "first.deck"), (3, "first.deck" + ending)]
    ]
    with pytest.raises(ValueError, match="file_suffix"):
        FileSplit().router(cfg)
    assert set(tmp_path.iterdir()) == {source}


@pytest.mark.parametrize("ending", [" ", "."])
def test_windows_case_aliases_preserve_outputs(tmp_path, ending):
    cfg = {"Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"}, "input": []}
    for load, extension in [(300, "dat"), (50, "dat" + ending)]:
        source = tmp_path / str(load)
        source.write_text(f"LOAD={load}\n")
        cfg["input"].append({
            "output_basename": "case", "file_extension": extension,
            "input_files": [[source]], "input_file_labels": [[""]],
        })
    with pytest.raises(ValueError, match="file_extension"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert not list(tmp_path.glob("case*"))


@pytest.mark.parametrize("alias", ["first.", "first ", "first./nested", r"first \nested"])
def test_windows_case_directory_aliases_precede_all_writes(tmp_path, alias):
    cfg = {"Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"}, "input": []}
    for load, directory in [(300, "first"), (50, alias)]:
        source = tmp_path / str(load)
        source.write_text(f"LOAD={load}\n")
        cfg["input"].append({
            "output_dir": directory, "output_basename": "case", "file_extension": "dat",
            "input_files": [[source]], "input_file_labels": [[""]],
        })
    with pytest.raises(ValueError, match="output_dir"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert set(tmp_path.iterdir()) == {tmp_path / "300", tmp_path / "50"}


@pytest.mark.parametrize("collision", ["input", "output", "own-output", "symlink", "hardlink"])
def test_batch_collisions_precede_all_writes(tmp_path, collision):
    source = tmp_path / "source.dat"
    source.write_text("LOAD=50\n")
    batch = tmp_path / "run_0.bat"
    original = batch if collision == "input" else tmp_path / "original.dat"
    original.write_text("LOAD=300\n")
    if collision == "symlink":
        batch.symlink_to(original)
    elif collision == "hardlink":
        batch.hardlink_to(original)
    first = {
        "output_basename": "first", "input_files": [[source]], "input_file_labels": [[""]],
        "batch": {"flag": True, "extension": True, "content": "solve"},
    }
    second = {
        "output_basename": "second", "input_files": [[original]], "input_file_labels": [[""]],
    }
    if collision in ("own-output", "output"):
        case = first if collision == "own-output" else second
        case.update(output_basename="run_0", file_extension="bat")
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    cfg = {"Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"},
           "input": [first, second]}
    with pytest.raises(ValueError, match="batch"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize("field,bad", [
    ("flag", np.nan), ("flag", "no"), ("flag", np.bool_(True)), ("extension", None),
    *(("content", bad) for bad in [*INVALID_SCALARS, np.int32(1), " ", "bad\x00command"]),
])
def test_invalid_batch_precedes_all_writes(tmp_path, field, bad):
    part = tmp_path / "part.dat"
    part.write_text("LOAD=300\n")
    case = {
        "output_basename": "case", "input_files": [[part]], "input_file_labels": [[""]],
        "batch": {"flag": True, "extension": True, "content": "solve", field: bad},
    }
    cfg = {"Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"}, "input": [case]}
    with pytest.raises(ValueError, match="batch"):
        FileConcatenate().concatenate_files_2d_array(cfg)
    assert set(tmp_path.iterdir()) == {part}


@pytest.mark.parametrize("field", ["idx", "target"])
@pytest.mark.parametrize("bad", [*INVALID_SCALARS, " "])
def test_invalid_batch_arguments_preserve_command_file(tmp_path, field, bad):
    cfg = {"Analysis": {"analysis_root_folder": tmp_path, "file_name": "run"}}
    case = {"batch": {"flag": True, "extension": True, "content": "solve"}}
    path = tmp_path / "run_0.bat"
    path.write_text("original\n")
    idx = bad if field == "idx" else np.int32(0)
    files = {"ext": ["valid.dat", bad if field == "target" else "other.dat"]}
    with pytest.raises(ValueError, match="batch"):
        FileConcatenate().prepare_custom_batch(cfg, case, idx, files)
    assert path.read_text() == "original\n"
    assert set(tmp_path.iterdir()) == {path}
