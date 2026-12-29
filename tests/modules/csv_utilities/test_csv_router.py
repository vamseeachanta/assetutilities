"""CSV expectations are independent counts of the literal synthetic rows."""

import csv
import gzip
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml

from assetutilities.modules.csv_utilities.csv_utilities_router import CSVUtilitiesRouter


@pytest.mark.parametrize("legacy", [False, True])
def test_encoding_fallback_and_alias(tmp_path, legacy):
    """Header name/value has 2 columns; cafe/accent and tea give 2 rows.

    Latin-1 byte e9 cannot decode as UTF-8, so the fallback must be latin-1.
    """
    source = tmp_path / "sample.csv"
    source.write_bytes("name,value\ncafé,2\ntea,3\n".encode("latin-1"))
    cfg = {
        "Analysis": {
            "analysis_root_folder": str(tmp_path),
            "result_folder": str(tmp_path / "out"),
        },
        "csv_utilities": {"txt_file" if legacy else "input_file": source.name},
    }
    result = CSVUtilitiesRouter().router(cfg)["csv_utilities"]["results"]
    summary = yaml.safe_load(Path(result["summary"]).read_text(encoding="utf-8"))
    assert summary["encoding_used"] == "latin-1"
    assert summary["n_rows"] == 2
    assert summary["n_columns"] == 2
    assert summary["columns"] == ["name", "value"]
    normalized = Path(result["normalized"]).read_text(encoding="utf-8")
    assert normalized == "name,value\ncafé,2\ntea,3\n"
    assert b"\r\n" not in Path(result["normalized"]).read_bytes()
    assert b"\r\n" not in Path(result["summary"]).read_bytes()


def test_explicit_encoding_delimiter_and_row_limit(tmp_path):
    """Two literal input rows truncated to the requested first row."""
    source = tmp_path / "sample.csv"
    with source.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("name;value\nred;2\nblue;3\n")
    cfg = {
        "Analysis": {"result_folder": str(tmp_path / "out")},
        "csv_utilities": {
            "input_file": str(source),
            "encoding": "utf-8",
            "delimiter": ";",
            "nrows": 1,
        },
    }
    rows = CSVUtilitiesRouter().router(cfg)["csv_utilities"]["results"]
    summary = yaml.safe_load(Path(rows["summary"]).read_text(encoding="utf-8"))
    assert summary["encoding_used"] == "utf-8"
    assert summary["n_rows"] == 1
    assert summary["delimiter"] == ";"
    assert "blue" not in Path(rows["normalized"]).read_text(encoding="utf-8")


def test_explicit_encoding_does_not_silently_fallback(tmp_path):
    source = tmp_path / "bad.csv"
    source.write_bytes(b"name\n\xe9\n")
    cfg = {
        "Analysis": {"result_folder": str(tmp_path / "out")},
        "csv_utilities": {"input_file": str(source), "encoding": "utf-8"},
    }
    with pytest.raises(UnicodeDecodeError):
        CSVUtilitiesRouter().router(cfg)


@pytest.mark.parametrize(
    "options", [{}, {"input_file": ""}, {"txt_file": ""}, {"input_file": None}]
)
def test_missing_input_reports_required_aliases(tmp_path, options):
    cfg = {
        "Analysis": {"result_folder": tmp_path.as_posix()},
        "csv_utilities": options,
    }
    with pytest.raises(
        ValueError, match=r"^csv_utilities requires input_file \(or txt_file\)$"
    ):
        CSVUtilitiesRouter().router(cfg)


def normalize(source, folder, **options):
    cfg = {
        "Analysis": {"result_folder": str(folder)},
        "csv_utilities": {"input_file": str(source), **options},
    }
    return CSVUtilitiesRouter().router(cfg)["csv_utilities"]["results"]


@pytest.mark.parametrize("record,reason", [("0,130,5", "fields"), ("1\x0030", "NUL")])
def test_limit_validates_first_nonblank_record(tmp_path, record, reason):
    source = tmp_path / "run.csv"
    source.write_text(f"load_kN\n   \n{record}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        normalize(source, tmp_path, nrows=1)
    assert not list(tmp_path.glob("run_*"))


@pytest.mark.parametrize("nrows", [0, np.int32(1), 2, 3])
def test_limit_counts_quoted_blanks_and_multiline_fields(tmp_path, nrows):
    source = tmp_path / "run.csv"
    rows = ['"   "\n', '"one\n   \ntwo"\n', '001\n']
    source.write_text("tag\n \t\n" + "".join(rows) + "bad,\x00\n", encoding="utf-8")
    result = normalize(source, tmp_path, nrows=nrows)
    expected = ["   \n", *rows[1:]]
    normalized = Path(result["normalized"]).read_text(encoding="utf-8")
    assert normalized == "tag\n" + "".join(expected[:nrows])
    assert yaml.safe_load(Path(result["summary"]).read_text(encoding="utf-8"))["n_rows"] == nrows


@pytest.mark.parametrize("delimiter,data", [
    (",", "t,P\n0,130\n1,140\n   \n"),
    (None, "t,P\n0,130\n1,140\n"),
    (r"\s+", "t P\n0 130\n1 140\n"),
    (r"\|\|", "t||P\n0||130\n1||140\n"),
    (r"\|+", "t||P\n0|130\n1||140\n"),
])
def test_supported_delimiters(tmp_path, delimiter, data):
    source = tmp_path / "run.csv"
    source.write_text(data, encoding="utf-8")
    result = normalize(source, tmp_path, delimiter=delimiter)
    assert Path(result["normalized"]).read_text(encoding="utf-8") == "t,P\n0,130\n1,140\n"
    summary = yaml.safe_load(Path(result["summary"]).read_text(encoding="utf-8"))
    assert summary["delimiter"] == delimiter
    assert (summary["n_rows"], summary["n_columns"]) == (2, 2)


def test_whitespace_separator_preserves_quoted_text(tmp_path):
    source = tmp_path / "run.csv"
    source.write_text(' t\t tag \n0   "a  b"\n1\t"c\t\nd"\n', encoding="utf-8")
    result = normalize(source, tmp_path, delimiter=r"\s+")
    assert Path(result["normalized"]).read_text(encoding="utf-8") == 't,tag\n0,a  b\n1,"c\t\nd"\n'


def test_inch_mark_cannot_hide_a_surplus_field(tmp_path):
    source = tmp_path / "pipe.csv"
    source.write_bytes(b'size P\n12" 130\nA\t120 50\n')
    with pytest.raises(ValueError, match="Expected 2 fields, got 3 at data row 2"):
        normalize(source, tmp_path, delimiter=r"\s+")
    assert not list(tmp_path.glob("pipe_*"))


def test_inch_marks_and_quoted_tabs_keep_their_loads(tmp_path):
    source = tmp_path / "pipe.csv"
    source.write_bytes(b'size\tP\n12"\t130\n8"\t140\n6" 150\n"two""\t\npieces"\t160\n')
    result = normalize(source, tmp_path, delimiter=r"\s+")
    assert Path(result["normalized"]).read_bytes() == (
        b'size,P\n"12""",130\n"8""",140\n"6""",150\n"two""\t\npieces",160\n'
    )


@pytest.mark.parametrize("options", [{}, {"encoding": "utf-8"}])
@pytest.mark.parametrize("nrows", [0, np.int32(1)])
def test_limited_read_ignores_invalid_bytes_after_last_record(tmp_path, options, nrows):
    source = tmp_path / "run.csv"
    source.write_bytes(b"tag,P\ncaf\xc3\xa9,130\nbad\xff,120\n")
    result = normalize(source, tmp_path, nrows=nrows, **options)
    assert Path(result["normalized"]).read_text(encoding="utf-8") == (
        "tag,P\ncafé,130\n" if nrows else "tag,P\n"
    )
    assert yaml.safe_load(Path(result["summary"]).read_bytes())["encoding_used"] == "utf-8"


@pytest.mark.parametrize("encoding,invalid", [
    ("utf-8", b"\xff"),
    ("utf-16-le", b"\x00\xdc"),
    ("utf-32-be", b"\xff\xff\xff\xff"),
])
def test_limited_decoding_includes_multiline_record_in_gzip(tmp_path, encoding, invalid):
    source = tmp_path / "run.csv.gz"
    selected = 'tag,P\r\n \r\n"café\r\nnorth",130\r\n'
    source.write_bytes(gzip.compress(selected.encode(encoding) + invalid))
    result = normalize(source, tmp_path, nrows=1, encoding=encoding)
    assert Path(result["normalized"]).read_bytes() == 'tag,P\n"café\r\nnorth",130\n'.encode()
    with pytest.raises(UnicodeDecodeError):
        normalize(source, tmp_path, nrows=2, encoding=encoding)


def test_row_limit_preserves_a_fully_missing_column(tmp_path):
    source = tmp_path / "run.csv"
    source.write_text("tag,P\n001,\n002,\nextra,130,5\n", encoding="utf-8")
    result = normalize(source, tmp_path, delimiter=None, nrows=np.int32(2))
    assert Path(result["normalized"]).read_text(encoding="utf-8") == "tag,P\n001,\n002,\n"


@pytest.mark.parametrize("delimiter,record,reason", [
    (None, "0,130,5", "fields"),
    (r"\s+", "0 130 5", "fields"),
    (r"\s+", "1\x0030", "NUL"),
    (r"\|+", "0||130||5", "fields"),
])
def test_supported_delimiters_still_check_rows(tmp_path, delimiter, record, reason):
    source = tmp_path / "run.csv"
    source.write_text(f"load_kN\n\t\n{record}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        normalize(source, tmp_path, delimiter=delimiter, nrows=1)


def test_long_field_survives_normalization_and_limit_is_restored(tmp_path):
    source = tmp_path / "run.csv"
    data = "P,notes\n130," + "x" * 132_000 + "\n"
    source.write_text(data, encoding="utf-8")
    limit = csv.field_size_limit()
    result = normalize(source, tmp_path)
    assert Path(result["normalized"]).read_text(encoding="utf-8") == data
    assert csv.field_size_limit() == limit
    source.write_text(data + "140\n", encoding="utf-8")
    with pytest.raises(ValueError, match="fields"):
        normalize(source, tmp_path)
    assert csv.field_size_limit() == limit


@pytest.mark.parametrize("bad", [
    True, np.bool_(True), np.ma.masked, float("nan"), None, -1, 1.5, "1",
    timedelta(days=1), datetime(2024, 1, 1), np.timedelta64(1, "ns"),
    np.datetime64("2024-01-01"), 1+0j,
])
def test_invalid_row_limit_is_refused(tmp_path, bad):
    source = tmp_path / "run.csv"
    source.write_text("load_kN\n130\n", encoding="utf-8")
    with pytest.raises(ValueError, match="^nrows"):
        normalize(source, tmp_path, nrows=bad)
    assert not list(tmp_path.glob("run_*"))


@pytest.mark.parametrize("option,bad", [
    ("delimiter", False), ("delimiter", ""), ("delimiter", "\x00"), ("delimiter", "[("),
    ("encoding", None), ("encoding", np.bool_(False)), ("encoding", "  "),
    ("encoding", "not-an-encoding"), ("encoding", "base64"),
])
def test_invalid_parser_options_are_refused(tmp_path, option, bad):
    source = tmp_path / "run.csv"
    source.write_text("load_kN\n130\n", encoding="utf-8")
    with pytest.raises(ValueError, match=f"^{option}"):
        normalize(source, tmp_path, **{option: bad})
    assert not list(tmp_path.glob("run_*"))


@pytest.mark.parametrize("rows,reason", [
    ("0,130,5\n1,140,7\n", "fields"),
    ("0,1\x0030\n", "NUL"),
])
def test_malformed_readings_are_refused(tmp_path, rows, reason):
    source = tmp_path / "run.csv"
    source.write_text("time_s,load_kN\n" + rows, encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        normalize(source, tmp_path)
    assert not (tmp_path / "run_normalized.csv").exists()


@pytest.mark.parametrize("encoding,compressed", [
    ("utf-8", False), ("latin-1", False), ("utf-8-sig", True),
])
def test_literal_csv_fields_survive_normalization(tmp_path, encoding, compressed):
    source = tmp_path / ("run.csv.gz" if compressed else "run.csv")
    data = 'tag,zone,load_kN\n001,NA,25\n1,"café,\nEU",32\n'
    payload = data.encode(encoding)
    source.write_bytes(gzip.compress(payload) if compressed else payload)
    result = normalize(source, tmp_path)
    assert Path(result["normalized"]).read_text(encoding="utf-8") == data


@pytest.mark.parametrize("existing", ["both", "summary", "normalized", "changed"])
def test_same_stem_preserves_prior_outputs(tmp_path, existing):
    for side, load in [("east", 120), ("west", 50)]:
        folder = tmp_path / side
        folder.mkdir()
        (folder / "run.csv").write_text(f"load_kN\n{load}\n", encoding="utf-8")
    result = normalize(tmp_path / "east/run.csv", tmp_path)
    if existing == "summary":
        Path(result["normalized"]).unlink()
    if existing == "normalized":
        Path(result["summary"]).unlink()
    source = tmp_path / "west/run.csv"
    if existing == "changed":
        source = tmp_path / "east/run.csv"
        source.write_text("load_kN\n50\n", encoding="utf-8")
    before = {p: p.read_bytes() for p in tmp_path.glob("run_*")}
    with pytest.raises(FileExistsError):
        normalize(source, tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.glob("run_*")} == before
