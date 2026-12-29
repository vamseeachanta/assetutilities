# ABOUTME: Tests for turning a CSV file into a Word table and for searching a Word document.
# ABOUTME: Reads the written document back with python-docx; no Word program is needed.

import pytest
from assetutilities.common.update_deep import AttributeDict
from assetutilities.common.word_utilities import WordUtilities
from docx import Document


def _cfg(task, path, **extra):
    return AttributeDict(
        {"task": task, "files": AttributeDict({"file_name": str(path)}), **extra}
    )


def _table(path):
    (table,) = Document(path).tables
    return [[cell.text for cell in row.cells] for row in table.rows]


def test_numbers_keep_their_kind_and_decimals_are_rounded(tmp_path):
    # Whole numbers used to become 1.0 as soon as another column held decimals.
    source = tmp_path / "factors.csv"
    source.write_text("id,factor\n1,0.123456\n2,10.5\n")
    WordUtilities().router(_cfg("csv_to_docx", source))
    assert _table(tmp_path / "factors.docx") == [
        ["id", "factor"],
        ["1", "0.12"],
        ["2", "10.5"],
    ]


def test_csv_identifiers_and_region_keep_spelling(tmp_path):
    source = tmp_path / "welds.csv"
    source.write_text("weld,region\n001,NA\n01,\n")
    WordUtilities().router(_cfg("csv_to_docx", source))
    assert _table(tmp_path / "welds.docx") == [["weld", "region"], ["001", "NA"], ["01", ""]]


def test_csv_identifier_larger_than_uint64_stays_exact(tmp_path):
    source = tmp_path / "ids.csv"
    identifier = "123456789012345678901234"
    source.write_text(f"id\n{identifier}\n")
    WordUtilities().router(_cfg("csv_to_docx", source))
    assert _table(source.with_suffix(".docx")) == [["id"], [identifier]]


def test_csv_decimal_column_rounds_and_keeps_blank_cells(tmp_path):
    source = tmp_path / "loads.csv"
    source.write_text("case,kN\nA,1.23456\nB,\n")
    WordUtilities().router(_cfg("csv_to_docx", source))
    assert _table(source.with_suffix(".docx")) == [["case", "kN"], ["A", "1.23"], ["B", ""]]


def test_only_the_file_ending_is_changed(tmp_path):
    folder = tmp_path / "old.csv.files"
    folder.mkdir()
    (folder / "data.csv").write_text("name\nx\n")
    WordUtilities().router(_cfg("csv_to_docx", folder / "data.csv"))
    assert _table(folder / "data.docx") == [["name"], ["x"]]


@pytest.fixture
def document(tmp_path):
    path = tmp_path / "text.docx"
    doc = Document()
    for text in ("The riser is long.", "The pipe is short.", "Riser and pipe."):
        doc.add_paragraph(text)
    doc.save(path)
    return path


@pytest.mark.parametrize("given", ["pipe", ["pipe", "absent"]])
def test_search_returns_the_matching_paragraphs(document, given):
    cfg = _cfg("search_strings", document, search_strings=given)
    WordUtilities().router(cfg)
    found = cfg["word_utilities"]["search_strings"]
    assert found["pipe"] == ["The pipe is short.", "Riser and pipe."]
    assert found.get("absent", []) == []


def test_search_needs_a_text(document):
    with pytest.raises(ValueError, match="at least one text"):
        WordUtilities().router(_cfg("search_strings", document))


def test_unknown_task_is_refused(document):
    with pytest.raises(ValueError, match="Task not found"):
        WordUtilities().router(_cfg("other", document))
