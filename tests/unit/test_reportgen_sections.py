# ABOUTME: Tests for the section writers and the function decorator of the report generator.
# ABOUTME: Writes one small report as Markdown and as Word and compares the content.

import pytest
import sympy
from assetutilities.common.reportgen.decorator import explain_function
from assetutilities.common.reportgen.dom import DocumentDOM
from assetutilities.common.reportgen.section_writers import (
    SectionDocxWriter,
    SectionMarkdownWriter,
)
from docx import Document

TABLE = "| Item | Value |\n|:--|--:|\n| Load | 5 |\n\n| Span | 12 |"


@pytest.fixture
def dom(tmp_path, monkeypatch):
    monkeypatch.setattr(DocumentDOM, "_instance", None)  # one shared object otherwise
    document = DocumentDOM()
    document.initialize_dom_from_config(
        {
            "report_details": {
                "name": "Report",
                "project_name": "Sample",
                "project_num": "1",
                "engineer": "A",
                "reviewer": "B",
                "date": "2026-01-01",
                "target_file_stub": "report",
            },
            "important_paths": {
                "project_root": str(tmp_path),
                "outputs_path": str(tmp_path),
            },
            "sections_L1": [
                {
                    "name": "Loads",
                    "paragraphs": [
                        ["First text", {"type": "markdown_table", "content": TABLE}]
                    ],
                    "sections_L2": [
                        {
                            "name": "Details",
                            "paragraphs": [
                                ["Deep text", {"type": "markdown_table", "content": TABLE}]
                            ],
                        }
                    ],
                }
            ],
        }
    )
    document.first_section.paragraphs.append({"type": "text", "content": "Opening"})
    return document


def _write(writer_class, dom, folder, name):
    writer = writer_class(dom)
    writer.output_dir, writer.target_file = str(folder), name
    writer.flush()
    return folder / name


def test_markdown_report_has_every_level_in_order(dom, tmp_path):
    text = _write(SectionMarkdownWriter, dom, tmp_path, "r.md").read_text("utf-8")
    parts = ["# Report", "Sample", "Opening", "## Loads", "First text", "| Load | 5 |"]
    parts += ["### Details", "Deep text"]
    positions = [text.index(part) for part in parts]
    assert positions == sorted(positions)
    assert text.count("| Span | 12 |") == 2


def test_word_report_has_headings_texts_and_tables(dom, tmp_path):
    document = Document(_write(SectionDocxWriter, dom, tmp_path, "r.docx"))
    styles = {p.text: p.style.name for p in document.paragraphs}
    assert styles["Report"] == "Title"
    assert styles["Loads"] == "Heading 1"
    assert styles["Details"] == "Heading 2"
    assert {"Opening", "First text", "Deep text"} <= set(styles)
    assert len(document.tables) == 3
    rows = [[cell.text for cell in row.cells] for row in document.tables[1].rows]
    # The blank line inside the Markdown table is not a row.
    assert rows == [["Item", "Value"], ["Load", "5"], ["Span", "12"]]
    assert document.tables[1].rows[0].cells[0].paragraphs[0].runs[0].bold


@pytest.mark.parametrize("writer", [SectionMarkdownWriter, SectionDocxWriter])
def test_writers_need_a_document(writer):
    with pytest.raises(TypeError, match="expects a DocumentDOM"):
        writer({})


def _explained(dom, function, *args, **kwargs):
    section = dom.add_section("calls")
    result = function(*args, **kwargs)
    return result, [paragraph["content"] for paragraph in section.paragraphs]


def test_decorator_documents_inputs_and_results(dom):
    x = sympy.Symbol("x")

    @explain_function("Doubles a value")
    def double(value, times=2):
        return value * times

    result, texts = _explained(dom, double, x)
    assert result == 2 * x
    assert "Doubles a value" in texts[0]
    assert "value: $x$" in texts[1]
    assert "times: 2" in texts[1]
    assert "return: $2 x$" in texts[2]
    assert double.__name__ == "double"


def test_decorator_documents_several_results_and_no_inputs(dom):
    @explain_function()
    def pair():
        return 1, sympy.Symbol("y")

    result, texts = _explained(dom, pair)
    assert result == (1, sympy.Symbol("y"))
    assert "no input parameters" in texts[0]
    assert "return_0: 1" in texts[1]
    assert "return_1: $y$" in texts[1]
