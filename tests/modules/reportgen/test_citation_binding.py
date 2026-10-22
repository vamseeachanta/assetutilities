"""Citation formatting contracts from issue #79; all fixtures are synthetic.

Expected strings are assembled by hand: look up the bound revision, then join
code, revision, optional section prefixed with §, and optional page prefixed
with p. in square brackets. Locators are formatting examples, not assertions
about standard contents. No engineering constants or acceptance limits apply.
"""

import copy
import hashlib
import re
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup
from docx import Document

from assetutilities.common.reportgen import ReportGenerator, run
from assetutilities.common.reportgen.citations import (
    DISCLOSURE_TEXT,
    build_disclosure_section,
    build_provenance_section,
    parse_references,
    render_citation,
)
from assetutilities.common.reportgen.dom import DocumentDOM
from assetutilities.common.reportgen.writers import (
    DefaultMDWriter,
    ReportWriterRegistry,
)
from assetutilities.workflow_api import envelope


@pytest.fixture(autouse=True)
def reset_dom():
    DocumentDOM._instance = None
    yield
    DocumentDOM._instance = None


@pytest.fixture
def config(tmp_path):
    return {
        "important_paths": {
            "project_root": tmp_path.as_posix(),
            "outputs_path": "outputs",
        },
        "report_details": {
            "name": "Citation example",
            "project_name": "Synthetic example",
            "project_num": "example",
            "engineer": "TBD",
            "reviewer": "TBD",
            "date": "not issued",
            "target_file_stub": "report",
            "target_report_type": "md",
        },
        "references": [
            {"code_id": "DNV-OS-E301", "publisher": "DNV", "revision": "example"}
        ],
        "sections_L1": [
            {
                "name": "Results",
                "paragraphs": [[{"type": "citation", "code_id": "DNV-OS-E301"}]],
                "sections_L2": [
                    {
                        "name": "Detail",
                        "paragraphs": [
                            [{"type": "citation", "code_id": "DNV-OS-E301"}]
                        ],
                    }
                ],
            }
        ],
    }


def test_parse_references_copies_and_defaults(config):
    original = copy.deepcopy(config)
    refs = parse_references(config)
    assert refs == [{**config["references"][0], "source_sibling": "generic"}]
    refs[0]["revision"] = "changed"
    assert config == original
    assert parse_references({}) == []


@pytest.mark.parametrize(
    "references",
    [
        None,
        {},
        "standard",
        [None],
        [{}],
        [{"code_id": "", "revision": "example"}],
        [{"code_id": "DNV-OS-E301", "revision": ""}],
        [{"code_id": "DNV-OS-E301", "revision": 2018}],
        [{"code_id": "DNV-OS-E301", "revision": "example", "publisher": []}],
    ],
)
def test_invalid_references_fail_closed(references):
    with pytest.raises(ValueError, match="references"):
        parse_references({"references": references})


@pytest.mark.parametrize("extension", ["md", "docx", "html"])
@pytest.mark.parametrize("field", ["code_id", "publisher", "revision"])
@pytest.mark.parametrize(
    "line_break",
    [
        "\r",
        "\n",
        "\r\n",
        "\v",
        "\f",
        "\x1c",
        "\x1d",
        "\x1e",
        "\x85",
        "\u2028",
        "\u2029",
    ],
    ids=["cr", "lf", "crlf", "vt", "ff", "fs", "gs", "rs", "nel", "ls", "ps"],
)
def test_multiline_references_fail_before_output(
    config, tmp_path, extension, field, line_break
):
    config["references"][0][field] = f"Example{line_break}metadata"
    config["sections_L1"] = []
    config["report_details"].update(
        target_report_type=extension, timestamped_filename=False
    )
    with pytest.raises(ValueError, match=rf"references.*{field}"):
        run(config)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("position", ["section", "subsection"])
@pytest.mark.parametrize("registered", [False, True])
def test_custom_citation_writer_fails_before_output(
    config, tmp_path, monkeypatch, position, registered
):
    class CustomWriter(DefaultMDWriter):
        pass

    if registered:
        monkeypatch.setitem(ReportWriterRegistry._writers, "CustomWriter", CustomWriter)
    config["report_details"]["report_writer_class"] = "CustomWriter"
    if position == "section":
        config["sections_L1"][0]["sections_L2"] = []
    else:
        config["sections_L1"][0]["paragraphs"] = []
    with pytest.raises(ValueError, match="citation.*default writer"):
        run(config)
    assert not list(tmp_path.rglob("*.out.*"))


@pytest.mark.parametrize(
    "writer,extension",
    [
        ("DefaultMDWriter", "md"),
        ("DefaultDOCXWriter", "docx"),
        ("DefaultHTMLWriter", "html"),
    ],
)
def test_configured_default_writers_support_citations(
    config, tmp_path, writer, extension
):
    config["report_details"].update(
        report_writer_class=writer,
        target_report_type=extension,
        timestamped_filename=False,
    )
    run(config)
    assert (tmp_path / "outputs" / f"report.out.{extension}").is_file()


def test_custom_writer_without_citations_remains_supported(
    config, tmp_path, monkeypatch
):
    class CustomWriter(DefaultMDWriter):
        pass

    monkeypatch.setitem(ReportWriterRegistry._writers, "CustomWriter", CustomWriter)
    config["report_details"].update(
        report_writer_class="CustomWriter", timestamped_filename=False
    )
    config["sections_L1"] = [{"name": "Legacy", "paragraphs": [["Uncited text"]]}]
    run(config)
    assert "Uncited text" in (tmp_path / "outputs/report.out.md").read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize(
    "code_id", [" EXAMPLE-A", "EXAMPLE-A ", "\tEXAMPLE-A", "EXAMPLE-A\u00a0"]
)
@pytest.mark.parametrize("extension", ["md", "docx", "html"])
def test_padded_reference_identifier_fails_before_output(
    config, tmp_path, code_id, extension
):
    config["references"] = [
        {"code_id": "EXAMPLE-A", "revision": "example"},
        {"code_id": code_id, "revision": "example"},
    ]
    config["sections_L1"] = []
    config["report_details"]["target_report_type"] = extension
    with pytest.raises(ValueError, match="code_id"):
        run(config)
    assert not list(tmp_path.rglob("*.out.*"))


def test_duplicate_bindings_are_ambiguous(config):
    config["references"] *= 2
    with pytest.raises(ValueError, match="Duplicate"):
        parse_references(config)


@pytest.mark.parametrize(
    "locator,expected",
    [
        ({}, "[DNV-OS-E301 example]"),
        ({"section": 2, "page": 1}, "[DNV-OS-E301 example §2 p.1]"),
        ({"section": "example-clause"}, "[DNV-OS-E301 example §example-clause]"),
        ({"page": "12"}, "[DNV-OS-E301 example p.12]"),
        (
            {"section": "example-clause", "page": "12"},
            "[DNV-OS-E301 example §example-clause p.12]",
        ),
    ],
)
def test_render_citation(config, locator, expected):
    assert (
        render_citation({"code_id": "DNV-OS-E301", **locator}, parse_references(config))
        == expected
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("section", ""),
        ("section", " \t"),
        ("section", None),
        ("page", ""),
        ("page", " "),
        ("page", None),
        ("page", 0),
        ("page", -1),
        ("page", "0"),
        ("page", "-2"),
        ("page", "B"),
        ("page", "NaN"),
        ("page", float("inf")),
        ("page", True),
        ("page", 1.5),
    ],
)
def test_invalid_citation_locations_fail_closed(field, value):
    refs = [{"code_id": "example", "revision": "2026"}]
    with pytest.raises(ValueError, match=field):
        render_citation({"code_id": "example", field: value}, refs)


def test_citation_locations_are_trimmed():
    refs = [{"code_id": "example", "revision": "2026"}]
    assert (
        render_citation(
            {"code_id": "example", "section": " A.1 ", "page": " 2 "}, refs
        )
        == "[example 2026 §A.1 p.2]"
    )


@pytest.mark.parametrize("guide", ["api", "modules/documentation"])
def test_documented_binding_renders_as_shown(guide):
    path = Path(__file__).parents[3] / "docs" / guide / "report-citations.md"
    text = path.read_text(encoding="utf-8")
    example = yaml.safe_load(text.split("```yaml\n", 1)[1].split("```", 1)[0])
    citation = example["sections_L1"][0]["paragraphs"][0][0]
    assert render_citation(citation, parse_references(example)) in text


@pytest.mark.parametrize("field", ["section", "page"])
@pytest.mark.parametrize(
    "line_break",
    [
        "\r",
        "\n",
        "\r\n",
        "\v",
        "\f",
        "\x1c",
        "\x1d",
        "\x1e",
        "\x85",
        "\u2028",
        "\u2029",
    ],
    ids=["cr", "lf", "crlf", "vt", "ff", "fs", "gs", "rs", "nel", "ls", "ps"],
)
@pytest.mark.parametrize("extension", ["md", "docx", "html"])
def test_multiline_locators_fail_before_output(
    config, tmp_path, field, line_break, extension
):
    config["sections_L1"][0]["paragraphs"][0][0][field] = (
        f"first{line_break}{line_break}second"
    )
    config["report_details"]["target_report_type"] = extension
    with pytest.raises(ValueError, match=rf"Citation {field}.*single-line"):
        run(config)
    assert not list(tmp_path.rglob("*.out.*"))


@pytest.mark.parametrize("field", ["section", "page"])
@pytest.mark.parametrize("value", [True, False, 1.5])
def test_nontext_noninteger_locators_fail_before_output(config, tmp_path, field, value):
    config["sections_L1"][0]["paragraphs"][0][0][field] = value
    with pytest.raises(ValueError, match=rf"Citation {field}.*text or an integer"):
        run(config)
    assert not list(tmp_path.rglob("*.out.*"))


def test_unbound_citation_fails_before_output(config, tmp_path):
    config.pop("references")
    with pytest.raises(ValueError, match="Unbound"):
        run(config)
    assert not list(tmp_path.rglob("*.out.*"))


def test_disclosure_is_standardized():
    expected = (
        "Citations in this report reference an internal engineering-standards "
        "index by code identifier and revision. The full text of each cited "
        "standard is not included and must be obtained from the respective "
        "publisher. This report does not reproduce copyrighted standard content."
    )
    assert DISCLOSURE_TEXT == expected
    assert build_disclosure_section().paragraphs == [
        {"type": "text", "content": expected}
    ]


def test_provenance_uses_shared_helpers(monkeypatch):
    """SHA-256 expected value hashes literal canonical JSON independently."""
    monkeypatch.setattr(
        envelope,
        "code_version",
        lambda name: {
            "package_version": "example-version",
            "git_sha": "example-revision",
        },
    )
    monkeypatch.setattr(envelope, "utc_now_iso", lambda: "example-UTC")
    content = build_provenance_section({"purpose": "example"}).paragraphs[0]["content"]
    digest = hashlib.sha256(b'{"purpose": "example"}').hexdigest()
    for expected in ("example-version", "example-revision", "example-UTC", digest):
        assert expected in content


def test_report_hash_ignores_output_location_but_tracks_inputs(config, tmp_path):
    def digest_row(cfg):
        section = build_provenance_section(cfg)
        text = section.paragraphs[0]["content"]
        return next(row for row in text.splitlines() if row.startswith("| Input sha256"))

    original = copy.deepcopy(config)
    first = digest_row(config)
    assert config == original
    config["important_paths"] = {
        key: str(tmp_path / "relocated" / key) for key in config["important_paths"]
    }
    assert digest_row(config) == first
    config["sections_L1"][0]["name"] = "Changed input"
    assert digest_row(config) != first


@pytest.mark.parametrize("option", ["provenance", "timestamped_filename"])
@pytest.mark.parametrize("value", ["false", "true", 0, 1, None, [], {}])
@pytest.mark.parametrize("has_refs", [True, False])
def test_nonboolean_options_fail_before_output(
    config, tmp_path, option, value, has_refs
):
    if not has_refs:
        config.pop("references")
        config["sections_L1"] = []
    target = config if option == "provenance" else config["report_details"]
    target[option] = value
    with pytest.raises(ValueError, match=option):
        run(config)
    assert not list(tmp_path.rglob("*.out.*"))


@pytest.mark.parametrize("value", ["false", 0, None])
def test_direct_writer_rejects_nonboolean_timestamp_option(config, tmp_path, value):
    generator = ReportGenerator()
    generator.initialize_from_config(config)
    generator.dom.report_details["timestamped_filename"] = value
    with pytest.raises(ValueError, match="timestamped_filename"):
        DefaultMDWriter(generator.dom)
    assert not list(tmp_path.rglob("*.out.*"))


@pytest.mark.parametrize(
    "has_refs,flag,expected",
    [
        (True, None, True),
        (True, False, False),
        (True, True, True),
        (False, None, False),
        (False, False, False),
        (False, True, True),
    ],
)
def test_provenance_opt_in_and_out(config, has_refs, flag, expected):
    if not has_refs:
        config.pop("references")
        config["sections_L1"] = []
    if flag is not None:
        config["provenance"] = flag
    generator = ReportGenerator()
    generator.initialize_from_config(config)
    names = [s.name for s in generator.dom.sections]
    assert ("Provenance" in names) is expected
    assert ("References" in names) is has_refs
    assert ("Disclosure" in names) is has_refs


@pytest.mark.parametrize("extension", ["md", "docx", "html"])
def test_all_writer_positions_and_appendices(config, tmp_path, extension):
    config["report_details"].update(
        target_report_type=extension, timestamped_filename=False
    )
    original = copy.deepcopy(config)
    generator = ReportGenerator()
    generator.initialize_from_config(config)
    generator.dom.first_section.paragraphs.append(
        {"type": "citation", "code_id": "DNV-OS-E301"}
    )
    generator.flush_report()
    target = tmp_path / "outputs" / f"report.out.{extension}"
    if extension == "docx":
        doc = Document(target)
        content = "\n".join(p.text for p in doc.paragraphs)
        content += "\n" + "\n".join(
            c.text for t in doc.tables for r in t.rows for c in r.cells
        )
    else:
        content = target.read_text(encoding="utf-8")
        assert b"\r" not in target.read_bytes()
    assert content.count("[DNV-OS-E301 example]") == 3
    assert config == original
    for expected in (
        "References", "Disclosure", "Provenance", DISCLOSURE_TEXT,
        envelope.input_hash({k: v for k, v in original.items() if k != "important_paths"}),
    ):
        assert expected in content
    assert str(tmp_path) not in content
    if extension == "html":
        assert '<span class="citation">[DNV-OS-E301 example]</span>' in content
        assert "<table>" in content
        assert "http" not in content.lower()


def test_html_escapes_headings_text_citations_and_table_cells(config, tmp_path):
    config["report_details"].update(
        target_report_type="html", timestamped_filename=False
    )
    config["report_details"]["name"] = "<script>heading &</script>"
    config["references"][0]["revision"] = "<script>revision &</script>"
    config["sections_L1"][0]["paragraphs"].append(
        [
            "<script>text &</script>",
            {
                "type": "markdown_table",
                "content": "| <tag> |\n|---|\n| <script>cell &</script> |",
            },
        ]
    )
    run(config)
    content = (tmp_path / "outputs/report.out.html").read_text(encoding="utf-8")
    assert "<script>" not in content
    for value in ("heading", "revision", "text", "cell"):
        assert f"&lt;script&gt;{value} &amp;&lt;/script&gt;" in content
    assert "&lt;tag&gt;" in content


def test_html_output_uses_utf8_and_lf(config, tmp_path):
    config["report_details"].update(
        name="Résumé – Δ", target_report_type="html", timestamped_filename=False
    )
    config["sections_L1"] = [{"name": "Results", "paragraphs": [["Café\nSecond line"]]}]
    run(config)
    raw = (tmp_path / "outputs/report.out.html").read_bytes()
    assert raw.startswith(b"<!doctype html>\n")
    assert b"\r" not in raw
    document = BeautifulSoup(raw.decode("utf-8"), "html.parser")
    assert document.title.string == "Résumé – Δ"
    assert document.find("p", string="Café\nSecond line") is not None


def test_default_filename_remains_timestamped(config):
    generator = ReportGenerator()
    generator.initialize_from_config(config)
    writer = DefaultMDWriter(generator.dom)
    assert re.fullmatch(r"report\.\d{6}-\d{6}\.out\.md", writer.target_file)


def test_reinitialization_drops_citations_and_appendices(config):
    generator = ReportGenerator()
    generator.initialize_from_config(config)
    config.pop("references")
    config["sections_L1"] = [{"name": "Legacy", "paragraphs": [["Uncited text"]]}]
    generator.initialize_from_config(config)
    assert generator.dom.references == []
    assert [s.name for s in generator.dom.sections] == ["Legacy"]


def test_legacy_markdown_is_unchanged(config, tmp_path):
    """Expected Markdown is written out from the legacy layout, independently."""
    config.pop("references")
    config["report_details"]["timestamped_filename"] = False
    config["sections_L1"] = [
        {
            "name": "Legacy",
            "paragraphs": [["Uncited text"]],
            "sections_L2": [{"name": "Notes", "paragraphs": [["Detail"]]}],
        }
    ]
    run(config)
    assert (tmp_path / "outputs/report.out.md").read_text(encoding="utf-8") == (
        "# Citation example\n"
        "| | |\n|:--|--:|\n"
        "| Project Name | Synthetic example |\n"
        "| Project # | example |\n| Engineer | TBD |\n"
        "| Checker | TBD |\n| Date | not issued |\n\n"
        "## Legacy\nUncited text\n### Notes\nDetail\n"
    )


@pytest.mark.parametrize(
    "path", sorted(Path(__file__).parent.glob("*.yml")), ids=lambda p: p.stem
)
def test_legacy_configurations_gain_no_automatic_sections(path):
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    generator = ReportGenerator()
    generator.initialize_from_config(cfg)
    assert generator.dom.references == []
    assert [s.name for s in generator.dom.sections] == [
        s["name"] for s in cfg.get("sections_L1", [])
    ]


@pytest.mark.parametrize("extension", ["md", "docx", "html"])
@pytest.mark.parametrize("publisher", [None, "", " \t"])
def test_reference_metadata_and_escaped_table_pipes_roundtrip(
    config, tmp_path, extension, publisher
):
    config["references"] = [
        {
            "code_id": "EXAMPLE-A",
            "publisher": "Example | publisher",
            "revision": "edition-A",
            "title": "Example title",
            "source_sibling": "generic",
        },
        {"code_id": "EXAMPLE-B", "revision": "edition-B"},
    ]
    if publisher is not None:
        config["references"][1]["publisher"] = publisher
    config["sections_L1"] = []
    config["report_details"].update(
        target_report_type=extension, timestamped_filename=False
    )
    run(config)
    target = tmp_path / "outputs" / f"report.out.{extension}"
    if extension == "md":
        table = target.read_text(encoding="utf-8").split("## References\n")[1]
        assert table.split("## Disclosure\n")[0].strip().splitlines() == [
            "| Code | Publisher | Revision |",
            "| --- | --- | --- |",
            r"| EXAMPLE-A | Example \| publisher | edition-A |",
            "| EXAMPLE-B | Not supplied | edition-B |",
        ]
    else:
        if extension == "docx":
            table = Document(target).tables[1]
            rows = [[cell.text for cell in row.cells] for row in table.rows]
        else:
            document = BeautifulSoup(target.read_text(encoding="utf-8"), "html.parser")
            table = document.find("h2", string="References").find_next_sibling("table")
            rows = [
                [cell.get_text() for cell in row.find_all(["th", "td"])]
                for row in table.find_all("tr")
            ]
        assert rows == [
            ["Code", "Publisher", "Revision"],
            ["EXAMPLE-A", "Example | publisher", "edition-A"],
            ["EXAMPLE-B", "Not supplied", "edition-B"],
        ]


def test_example_runs_with_outputs_in_scratch(tmp_path):
    path = Path(__file__).parents[3] / "examples/workflows/reportgen/input.yml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["important_paths"]["project_root"] = tmp_path.as_posix()
    run(config)
    content = next(tmp_path.rglob("*.out.md")).read_text(encoding="utf-8")
    for expected in (
        "[DNVGL-OS-E301 2018-07]",
        "[OCIMF-MEG4 2018]",
        "[NIST-SP-811 2008 §4.3, table 5]",
        "## References",
        "## Disclosure",
        "## Provenance",
    ):
        assert expected in content
    assert str(tmp_path) not in content


def test_structured_report_bindings(tmp_path):
    import json

    from assetutilities.common.reportgen.citations import DISCLOSURE_TEXT
    from assetutilities.common.reportgen.standard import write_docx

    source = (
        Path(__file__).parents[3] / "examples/workflows/reportgen/standard-report.json"
    )
    report = json.loads(source.read_text(encoding="utf-8"))
    report["references"] = [
        {"code_id": "NIST-SP-811", "revision": "2008", "publisher": "NIST"},
        {"code_id": "EXAMPLE", "revision": "1"},
    ]
    report["sections"][3]["blocks"].append(
        {"type": "citation", "code_id": "NIST-SP-811", "section": "4.3, table 5"}
    )
    original = copy.deepcopy(report)
    first = write_docx(report, tmp_path / "first.docx")
    second = write_docx(report, tmp_path / "second.docx")
    assert first.read_bytes() == second.read_bytes()
    assert report == original
    document = Document(first)
    text = "\n".join(p.text for p in document.paragraphs)
    assert "[NIST-SP-811 2008 §4.3, table 5]" in text
    assert DISCLOSURE_TEXT in text
    assert any(
        "NIST-SP-811" in c.text
        for t in document.tables
        for r in t.rows
        for c in r.cells
    )
    assert any(
        [cell.text for cell in row.cells] == ["EXAMPLE", "Not supplied", "1"]
        for table in document.tables
        for row in table.rows
    )
    report["references"] = []
    with pytest.raises(ValueError, match="Unbound"):
        write_docx(report, tmp_path / "invalid.docx")
    assert not (tmp_path / "invalid.docx").exists()


@pytest.mark.pdf_integration
def test_citation_survives_pdf_conversion(tmp_path):
    import json

    from PyPDF2 import PdfReader

    from assetutilities.common.reportgen.standard import convert_pdf, write_docx

    source = (
        Path(__file__).parents[3] / "examples/workflows/reportgen/standard-report.json"
    )
    report = json.loads(source.read_text(encoding="utf-8"))
    report["references"] = [
        {"code_id": "NIST-SP-811", "revision": "2008", "publisher": "NIST"}
    ]
    report["sections"][3]["blocks"].append(
        {"type": "citation", "code_id": "NIST-SP-811", "section": "4.3"}
    )
    docx = write_docx(report, tmp_path / "citation.docx")
    pdf = convert_pdf(docx, tmp_path / "citation.pdf", tmp_path / "conversion")
    text = "\n".join(page.extract_text() for page in PdfReader(pdf).pages)
    assert "NIST-SP-811 2008" in text
    assert "must be obtained from the respective publisher" in " ".join(text.split())
