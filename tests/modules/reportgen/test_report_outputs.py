"""Read back synthetic load cases through the public report generator."""

import multiprocessing
import os
import stat
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextvars import Context
from datetime import date, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest
import sympy as sp
import yaml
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


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
@pytest.mark.parametrize("mask, expected", [(0o002, 0o664), (0o077, 0o600)])
def test_fixed_report_respects_umask_and_existing_mode(tmp_path, mask, expected):
    target = tmp_path / "loads.out.md"
    previous = os.umask(mask)
    try:
        run(config(tmp_path, ["First"]))
        assert stat.S_IMODE(target.stat().st_mode) == expected
        target.chmod(0o640)
        run(config(tmp_path, ["Second"]))
        assert stat.S_IMODE(target.stat().st_mode) == 0o640
    finally:
        os.umask(previous)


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


def test_unconfigured_generator_does_not_divert_decorated_results(tmp_path):
    from assetutilities.common.reportgen import explain_function

    @explain_function()
    def check(result):
        return result

    a = ReportGenerator()
    a.initialize_from_config(config(tmp_path, [], "md", None, "A"))
    a.dom.switch_to_section("Results")
    check("0.60 PASS")
    ReportGenerator()  # constructed only, never initialized or selected
    check("1.20 FAIL")
    a.flush_report()
    text = (tmp_path / "A.out.md").read_text()
    assert "0.60 PASS" in text and "1.20 FAIL" in text


def test_worker_checks_reach_selected_report(tmp_path):
    from assetutilities.common.reportgen import explain_function

    @explain_function()
    def check(case, load_kn):
        utilisation = load_kn / 150
        status = "PASS" if utilisation <= 1 else "FAIL"
        return f"{case} {utilisation:.2f} {status}"

    generator = ReportGenerator()
    generator.initialize_from_config(config(tmp_path, []))
    generator.dom.switch_to_section("Results")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(check, ["LC1", "LC2"], [np.int32(90), 180]))
    assert results == ["LC1 0.60 PASS", "LC2 1.20 FAIL"]

    generator.flush_report()
    text = (tmp_path / "loads.out.md").read_text()
    for result in results:
        assert text.count(f"return: {result}") == 1


def test_only_contexts_without_a_selection_follow_the_latest_report():
    from assetutilities.common.reportgen import DocumentDOM

    first = DocumentDOM().select()
    other = Context()
    second = other.run(DocumentDOM().select)
    assert DocumentDOM.current() is first
    assert Context().run(DocumentDOM.current) is second
    first.select()
    assert other.run(DocumentDOM.current) is second


WRITERS = [
    ("md", "SectionMarkdownWriter"),
    ("html", None),
    ("md", None),
    ("docx", "SectionDocxWriter"),
    ("docx", None),
]


def _run_trial_before_report(tmp_path, fmt="md", writer=None):
    from assetutilities.common.reportgen import explain_function

    @explain_function()
    def check(case, load_kn):
        status = "PASS" if load_kn <= 150 else "FAIL"
        return f"{case} {load_kn / 150:.2f} {status}"

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(check, "Trial", 75).result() == "Trial 0.50 PASS"
        generator = ReportGenerator()
        generator.initialize_from_config(config(tmp_path, [], fmt, writer))
        generator.dom.switch_to_section("Results")
        assert check("LC1", 90) == "LC1 0.60 PASS"
        assert pool.submit(check, "LC2", np.int32(180)).result() == "LC2 1.20 FAIL"
        generator.flush_report()


@pytest.mark.parametrize("fmt, writer", WRITERS)
def test_reused_worker_follows_first_report_after_trial(tmp_path, fmt, writer):
    # Start with no report, regardless of selections made by earlier tests.
    with ProcessPoolExecutor(
        max_workers=1, mp_context=multiprocessing.get_context("spawn")
    ) as process:
        process.submit(_run_trial_before_report, tmp_path, fmt, writer).result()

    path = tmp_path / f"loads.out.{fmt}"
    if fmt == "docx":
        text = "\n".join(p.text for p in Document(path).paragraphs)
    else:
        text = path.read_text()
    assert text.count("LC1 0.60 PASS") == 1
    assert text.count("LC2 1.20 FAIL") == 1
    assert "Trial" not in text


def test_reused_worker_follows_reports_without_configured_sections(tmp_path):
    from assetutilities.common.reportgen import explain_function

    @explain_function()
    def check(result):
        return result

    with ThreadPoolExecutor(max_workers=1) as pool:
        for stub, result in [("A", "0.60 PASS"), ("B", "1.20 FAIL")]:
            generator = ReportGenerator()
            data = config(tmp_path, [], stub=stub)
            del data["sections_L1"]
            generator.initialize_from_config(data)
            pool.submit(check, result).result()
            generator.flush_report()
            assert f"return: {result}" in (tmp_path / f"{stub}.out.md").read_text()


def test_reused_worker_follows_next_report_after_sympy_expression(tmp_path):
    from assetutilities.common.reportgen import explain_function

    @explain_function()
    def check(load):
        status = "FAIL" if load > 150 else "PASS"
        return f"{load / 150:.2f} {status}"

    with ThreadPoolExecutor(max_workers=1) as pool:
        first = ReportGenerator()
        data = config(tmp_path, [], stub="A")
        del data["sections_L1"]
        first.initialize_from_config(data)
        ratio = sp.Symbol("F") / 150
        pool.submit(first.dom.add_sympy_expression, "Ratio", ratio).result()
        first.flush_report()

        second = ReportGenerator()
        second.initialize_from_config(config(tmp_path, [], stub="B"))
        second.dom.switch_to_section("Results")
        assert check(90) == "0.60 PASS"
        assert pool.submit(check, np.int32(180)).result() == "1.20 FAIL"
        second.flush_report()

    assert "Ratio\n\\frac{F}{150}" in (tmp_path / "A.out.md").read_text()
    text = (tmp_path / "B.out.md").read_text()
    assert text.count("return: 0.60 PASS") == 1
    assert text.count("return: 1.20 FAIL") == 1
    assert "Ratio" not in text
    assert len(first.dom.current_section.paragraphs) == 2


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        None,
        np.nan,
        np.int32(1),
        timedelta(days=1),
        datetime(2026, 1, 1),
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
        1j,
        "\ud800",
    ],
)
@pytest.mark.parametrize("field", ["text", "expr"])
def test_invalid_sympy_argument_leaves_report_unchanged(field, invalid):
    from assetutilities.common.reportgen import DocumentDOM

    dom = DocumentDOM()
    args = {"text": "Ratio", "expr": sp.Symbol("F")}
    args[field] = invalid
    with pytest.raises(ValueError):
        dom.add_sympy_expression(**args)
    assert dom.sections == []


@pytest.mark.parametrize("expr", [sp.nan, sp.oo, sp.I, sp.Symbol("\ud800")])
def test_invalid_sympy_expression_leaves_no_label(expr):
    from assetutilities.common.reportgen import DocumentDOM

    dom = DocumentDOM()
    section = dom.add_section("Results")
    with pytest.raises(ValueError):
        dom.add_sympy_expression("Ratio", expr)
    assert section.paragraphs == []


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        None,
        np.nan,
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
        1j,
        "\ud800",
    ],
)
def test_invalid_paragraph_cannot_select_another_report(invalid):
    from assetutilities.common.reportgen import DocumentDOM

    active = DocumentDOM().select()
    other = DocumentDOM()
    with pytest.raises(ValueError):
        other.add_paragraph(invalid)
    assert DocumentDOM.current() is active
    assert other.sections == []


@pytest.mark.parametrize(
    "fmt, writer", [("docx", "SectionDocxWriter"), ("docx", None), ("html", None)]
)
@pytest.mark.parametrize(
    "table",
    [
        "Case|Load|Check\nLC1|135|FAIL\nLC2|80|PASS",
        "|Case|Load|\n|---||\n|LC1|135|",
        "|Case|Load|\n|nan|---|\n|LC1|135|",
    ],
)
def test_missing_separator_rejected_before_writing(tmp_path, fmt, writer, table):
    para = {"type": "markdown_table", "content": table}
    with pytest.raises(ValueError, match="separator"):
        run(config(tmp_path, [para], fmt, writer))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("content", [None, 5, b"|A|\n|-|\n|1|", float("nan")])
def test_table_parser_refuses_non_text(content):
    from assetutilities.common.reportgen.writers import parse_markdown_table

    with pytest.raises(ValueError, match="text"):
        parse_markdown_table(content)


@pytest.mark.parametrize(
    "fmt, writer",
    [
        ("", "SectionDocxWriter"),
        ("", "DefaultDOCXWriter"),
        ("word", "DefaultDOCXWriter"),
        ("md", "SectionDocxWriter"),
        ("md", "DefaultHTMLWriter"),
        ("docx", "SectionMarkdownWriter"),
        ("html", "DefaultMDWriter"),
    ],
)
def test_incompatible_writer_keeps_previous_report(tmp_path, fmt, writer):
    target = tmp_path / "loads.out.md"
    target.write_text("135 kN FAIL")
    with pytest.raises(ValueError, match="writes"):
        run(config(tmp_path, [["80 kN PASS"]], fmt, writer))
    assert target.read_bytes() == b"135 kN FAIL"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("writer", [True, 1, np.int32(1), float("nan")])
def test_non_text_writer_class_rejected(tmp_path, writer):
    with pytest.raises(ValueError, match="report_writer_class"):
        run(config(tmp_path, [["80 kN PASS"]], "md", writer))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("reuse", [False, True])
@pytest.mark.parametrize("error", ["writes", "Unbound", "timestamped_filename"])
def test_rejected_initialization_keeps_active_report(tmp_path, error, reuse):
    from assetutilities.common.reportgen import DocumentDOM, explain_function

    @explain_function()
    def check(result):
        return result

    active = ReportGenerator()
    active.initialize_from_config(config(tmp_path, [], stub="A"))
    active.dom.switch_to_section("Results")
    check("0.60 PASS")

    rejected = active if reuse else ReportGenerator()
    data = config(tmp_path, [], stub="B")
    if error == "writes":
        data["report_details"]["report_writer_class"] = "SectionDocxWriter"
    elif error == "Unbound":
        data["sections_L1"][0]["paragraphs"] = [{"type": "citation", "code_id": "X"}]
    else:
        data["report_details"]["timestamped_filename"] = np.bool_(False)
    with pytest.raises(ValueError, match=error):
        rejected.initialize_from_config(data)

    check("1.20 FAIL")
    active.flush_report()
    text = (tmp_path / "A.out.md").read_text()
    assert "return: 0.60 PASS" in text and "return: 1.20 FAIL" in text
    assert DocumentDOM.current() is active.dom
    assert not (tmp_path / "B.out.md").exists()


@pytest.mark.parametrize("fmt", ["word", "docx ", " ", "md\n"])
@pytest.mark.parametrize("top_level", [False, True])
def test_unknown_format_keeps_existing_markdown(tmp_path, fmt, top_level):
    target = tmp_path / "loads.out.md"
    target.write_bytes(b"135 kN FAIL")
    data = config(tmp_path, ["80 kN PASS"])
    data["report_details"].pop("report_writer_class")
    (data if top_level else data["report_details"])["target_report_type"] = fmt
    with pytest.raises(ValueError, match="target_report_type"):
        run(data)
    assert target.read_bytes() == b"135 kN FAIL"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("writer", ["SectionDocxWriter", None])
@pytest.mark.parametrize(
    "value, expected",
    [(0, "0"), (135, "135"), (np.int32(0), "0"), (Decimal("125.3"), "125.3")],
)
def test_word_number_mappings_at_both_levels(tmp_path, writer, value, expected):
    number = {"type": "number", "content": value}
    label = {"type": "text", "content": "Remaining capacity (kN)"}
    data = config(tmp_path, [label, number], "docx", writer)
    data["sections_L1"][0]["sections_L2"] = [
        {"name": "Details", "paragraphs": [[number]]}
    ]
    run(data)
    doc = Document(tmp_path / "loads.out.docx")
    assert [p.text for p in doc.paragraphs][-4:] == [
        label["content"],
        expected,
        "Details",
        expected,
    ]


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.ma.array(1, mask=True),
        None,
        float("nan"),
        np.float32("inf"),
        Decimal("NaN"),
        Decimal("sNaN"),
        timedelta(days=1),
        np.timedelta64(1, "ns"),
        np.timedelta64("NaT"),
        date(2026, 1, 1),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        1j,
        np.complex64(1),
        "135 kN",
        "nan",
        "",
    ],
)
def test_number_mapping_rejects_invalid_content(tmp_path, value):
    with pytest.raises(ValueError, match="paragraph"):
        run(config(tmp_path, [{"type": "number", "content": value}]))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "item",
    [
        {"type": "number"},
        {"type": True, "content": 0},
        {"type": "number ", "content": 0},
        {"type": "markdown_table", "content": 0},
    ],
)
def test_malformed_mapping_rejected_before_writing(tmp_path, item):
    with pytest.raises(ValueError, match="paragraph"):
        run(config(tmp_path, [item]))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fmt", ["md", "html", "docx"])
@pytest.mark.parametrize(
    "value, expected",
    [
        (np.int64(5), "5"),
        (np.float32(5.5), "5.5"),
        (yaml.safe_load("2026-01-05"), "2026-01-05"),
    ],
)
def test_scalar_and_text_paragraphs_round_trip(tmp_path, fmt, value, expected):
    paragraphs = [value, [{"type": "text", "content": value}]]
    run(config(tmp_path, paragraphs, fmt))
    path = tmp_path / f"loads.out.{fmt}"
    if fmt == "docx":
        lines = [p.text for p in Document(path).paragraphs]
    elif fmt == "html":
        html = BeautifulSoup(path.read_text(), "html.parser")
        lines = [p.text for p in html.find_all("p")]
    else:
        lines = path.read_text().splitlines()
    assert lines[-2:] == [expected, expected]


def test_numpy_scalars_in_ordinary_paragraphs(tmp_path):
    data = config(
        tmp_path, [np.int32(0), {"type": "text", "content": np.float32(1.25)}]
    )
    run(data)
    assert (tmp_path / "loads.out.md").read_text().splitlines()[-2:] == ["0", "1.25"]


@pytest.mark.parametrize("writer", ["SectionDocxWriter ", "UnknownWriter"])
def test_unregistered_writer_does_not_replace_report(tmp_path, writer):
    with pytest.raises(ValueError, match="report_writer_class"):
        run(config(tmp_path, ["80 kN PASS"], "md", writer))
    assert not list(tmp_path.iterdir())


def test_writer_constructor_failure_keeps_active_report(tmp_path, monkeypatch):
    from assetutilities.common.reportgen import DocumentDOM
    from assetutilities.common.reportgen.writers import (
        DefaultMDWriter,
        ReportWriterRegistry,
    )

    class BrokenWriter(DefaultMDWriter):
        def __init__(self, dom):
            dom.add_section("Writer notes")
            raise ValueError("writer initialization failed")

    monkeypatch.setitem(ReportWriterRegistry._writers, "BrokenWriter", BrokenWriter)
    active = DocumentDOM().select()
    with pytest.raises(ValueError, match="writer initialization failed"):
        ReportGenerator().initialize_from_config(
            config(tmp_path, [], writer="BrokenWriter")
        )
    assert DocumentDOM.current() is active
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(DocumentDOM.current).result() is active


def test_direct_dom_rejects_unbound_citation_without_selecting(tmp_path):
    from assetutilities.common.reportgen import DocumentDOM

    active = DocumentDOM().select()
    data = config(tmp_path, [{"type": "citation", "code_id": "missing"}])
    with pytest.raises(ValueError, match="Unbound"):
        DocumentDOM().initialize_dom_from_config(data)
    assert DocumentDOM.current() is active


@pytest.mark.parametrize(
    "invalid",
    [
        False,
        np.bool_(True),
        np.ma.masked,
        None,
        np.nan,
        np.timedelta64(1, "ns"),
        np.datetime64("2026-01-01"),
        1j,
        "md",
    ],
)
def test_invalid_generator_config_rejected(invalid):
    with pytest.raises(ValueError, match="config"):
        ReportGenerator().initialize_from_config(invalid)


def test_legacy_pdf_rejected_before_selection(tmp_path):
    from assetutilities.common.reportgen import DocumentDOM

    active = DocumentDOM().select()
    with pytest.raises(ValueError, match="reporting_standard: P6"):
        ReportGenerator().initialize_from_config(config(tmp_path, [], "pdf"))
    assert DocumentDOM.current() is active


@pytest.mark.parametrize("level", ["sections_L1", "sections_L2"])
@pytest.mark.parametrize(
    "invalid", [False, None, "", [np.ma.masked], [{"name": np.nan}]]
)
def test_invalid_sections_rejected(tmp_path, level, invalid):
    data = config(tmp_path, [])
    parent = data if level == "sections_L1" else data["sections_L1"][0]
    parent[level] = invalid
    with pytest.raises(ValueError, match="section"):
        run(data)
    assert not list(tmp_path.iterdir())
