"""Read back synthetic load cases through the public report generator."""

from datetime import datetime

import pytest
from bs4 import BeautifulSoup
from docx import Document

from assetutilities.common.reportgen import ReportGenerator, run


def config(folder, paragraphs, fmt="md", writer=None, stub="loads"):
    return {
        "important_paths": {"project_root": str(folder), "outputs_path": ""},
        "report_details": {
            "name": "Load checks",
            "project_name": "Example",
            "project_num": "1",
            "engineer": "A",
            "reviewer": "B",
            "date": "2026-01-01",
            "target_file_stub": stub,
            "target_report_type": fmt,
            "report_writer_class": writer,
            "timestamped_filename": False,
        },
        "sections_L1": [{"name": "Results", "paragraphs": paragraphs}],
    }


def test_interleaved_generators_keep_their_own_results(tmp_path):
    a, b = ReportGenerator(), ReportGenerator()
    for generator, stub, result in [(a, "A", "1.20 FAIL"), (b, "B", "0.60 PASS")]:
        generator.initialize_from_config(
            config(tmp_path, [[result]], "md", "SectionMarkdownWriter", stub)
        )
    a.flush_report()
    text = (tmp_path / "A.out.md").read_text()
    assert "1.20 FAIL" in text and "0.60 PASS" not in text


@pytest.mark.parametrize(
    "fmt, writer", [("docx", "SectionDocxWriter"), ("docx", None), ("html", None)]
)
def test_optional_table_borders(tmp_path, fmt, writer):
    table = (
        "|Case|Load kN|Check|\n|---|---|---|\nLC1|125|FAIL\n|LC2|120|FAIL\nLC3|0|PASS|"
    )
    run(config(tmp_path, [[{"type": "markdown_table", "content": table}]], fmt, writer))
    if fmt == "docx":
        rows = Document(tmp_path / "loads.out.docx").tables[-1].rows[1:]
        values = [[cell.text for cell in row.cells] for row in rows]
    else:
        html = BeautifulSoup((tmp_path / "loads.out.html").read_text(), "html.parser")
        rows = html.find_all("table")[-1].tbody.find_all("tr")
        values = [[cell.text for cell in row.find_all("td")] for row in rows]
    assert values == [
        ["LC1", "125", "FAIL"],
        ["LC2", "120", "FAIL"],
        ["LC3", "0", "PASS"],
    ]


def test_section_word_escaped_pipe(tmp_path):
    table = "|Case|Load|\n|---|---|\n| A\\|B | 120 |"
    para = {"type": "markdown_table", "content": table}
    run(config(tmp_path, [[para]], "docx", "SectionDocxWriter"))
    row = Document(tmp_path / "loads.out.docx").tables[-1].rows[1]
    assert [cell.text for cell in row.cells] == ["A|B", "120"]


@pytest.mark.parametrize("row", ["|A|", "|A|120|FAIL|"])
def test_reject_wrong_table_width(tmp_path, row):
    para = {"type": "markdown_table", "content": "|Case|Load|\n|---|---|\n" + row}
    with pytest.raises(ValueError, match="column"):
        run(config(tmp_path, [[para]], "docx", "SectionDocxWriter"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("nested", [False, True])
def test_flat_paragraphs_and_citations(tmp_path, nested):
    data = config(tmp_path, [])
    section = data["sections_L1"][0]
    if nested:
        section["sections_L2"] = [{"name": "Details"}]
        section = section["sections_L2"][0]
    section["paragraphs"] = [{"type": "text", "content": "Load 120 kN FAIL"}]
    run(data)
    assert "Load 120 kN FAIL" in (tmp_path / "loads.out.md").read_text()
    section["paragraphs"] = [{"type": "citation", "code_id": "missing"}]
    with pytest.raises(ValueError, match="Unbound"):
        run(data)


@pytest.mark.parametrize("writer", ["SectionDocxWriter", None])
def test_word_numeric_results(tmp_path, writer):
    data = config(tmp_path, [["Load (kN)", 0, 5]], "docx", writer)
    data["sections_L1"][0]["sections_L2"] = [
        {"name": "Details", "paragraphs": [[-1, 1.25, 125.0]]}
    ]
    run(data)
    paragraphs = Document(tmp_path / "loads.out.docx").paragraphs
    assert [p.text for p in paragraphs][-7:] == [
        "Load (kN)",
        "0",
        "5",
        "Details",
        "-1",
        "1.25",
        "125",
    ]


@pytest.mark.parametrize("value", [None, False, float("nan"), float("inf")])
def test_invalid_scalar_rejected_before_writing(tmp_path, value):
    with pytest.raises(ValueError, match="paragraph"):
        run(config(tmp_path, [[value]], "docx"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "invalid, error", [({"type": "text"}, ValueError), ("\ud800", UnicodeEncodeError)]
)
def test_failed_regeneration_keeps_previous_report(tmp_path, invalid, error):
    data = config(
        tmp_path, [["Original load 120 kN FAIL"]], "md", "SectionMarkdownWriter"
    )
    run(data)
    target = tmp_path / "loads.out.md"
    before = target.read_bytes()
    data["sections_L1"][0]["paragraphs"] = [["Replacement", invalid]]
    with pytest.raises(error):
        run(data)
    assert target.read_bytes() == before
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize(
    "fmt, writer",
    [
        ("md", "SectionMarkdownWriter"),
        ("html", None),
        ("md", None),
        ("docx", "SectionDocxWriter"),
        ("docx", None),
    ],
)
def test_same_second_keeps_both_reports(tmp_path, monkeypatch, fmt, writer):
    class Frozen(datetime):
        @classmethod
        def now(cls):
            return cls(2026, 12, 26, 16, 6, 24)

    monkeypatch.setattr("assetutilities.common.reportgen.writers.datetime", Frozen)
    for result in ("135 kN FAIL", "80 kN PASS"):
        data = config(tmp_path, [[result]], fmt, writer)
        del data["report_details"]["timestamped_filename"]
        run(data)
    paths = list(tmp_path.glob(f"loads.*.out.{fmt}"))
    assert len(paths) == 2
    texts = [
        Document(p).paragraphs[-1].text if fmt == "docx" else p.read_text()
        for p in paths
    ]
    assert sorted("135 kN FAIL" in t for t in texts) == [False, True]
    assert sorted("80 kN PASS" in t for t in texts) == [False, True]


@pytest.mark.parametrize("value", [None, False])
@pytest.mark.parametrize("top_level", [False, True])
def test_nontext_format_is_invalid(tmp_path, value, top_level):
    data = config(tmp_path, [])
    (data if top_level else data["report_details"])["target_report_type"] = value
    with pytest.raises(ValueError, match="target_report_type"):
        run(data)


def test_empty_format_uses_markdown(tmp_path):
    run(config(tmp_path, [["120 kN FAIL"]], ""))
    assert "120 kN FAIL" in (tmp_path / "loads.out.md").read_text()
