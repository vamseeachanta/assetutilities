# ABOUTME: Synthetic findings for modules.submittal_qc.report (refs #380): JSON and Markdown
# ABOUTME: output, counts, DataFrame and int32 rows, NaN blanks, pipe escaping and refused values.
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from assetutilities.modules.submittal_qc import (build_report, check_cross_references,
                                                 check_register, report_json,
                                                 report_markdown, write_report)

REGISTER = [{"document_number": "PRJ-DR-0001", "revision": "A", "status": "IFR",
             "due_date": "2026-01-10"},
            {"document_number": "bad name", "revision": "C01", "status": "IFC",
             "due_date": "2026-03-01"}]
RULES = {"name_pattern": r"PRJ-[A-Z]{2}-\d{4}", "revision_pattern": r"[A-Z]|C\d{2}",
         "mandatory": ["document_number", "status"], "closed_statuses": ["IFC"]}
LINKS = [{"source": "PRJ-DR-0001", "target": "PRJ-DS-0009"}]


def _report():
    register = check_register(REGISTER, RULES, as_of=dt.date(2026, 2, 1))
    links = check_cross_references(REGISTER, LINKS)
    return build_report(register, links, title="QC | demo")


def test_counts_and_findings_from_both_checks():
    report = _report()
    assert report["total"] == 3
    assert report["counts"]["register"] == {"missing": 0, "naming": 1, "revision": 0,
                                            "bad_date": 0, "overdue": 1}
    assert report["counts"]["cross_references"]["broken_reference"] == 1
    assert [(f["row"], f["check"]) for f in report["register"]] == [(0, "overdue"), (1, "naming")]
    assert json.loads(report_json(report)) == report


def test_markdown_tables_escape_pipes():
    text = report_markdown(_report())
    assert text.startswith("# QC \\| demo\n\nFindings: 3\n")
    assert "| register | overdue | 1 |" in text
    assert "| 0 | PRJ-DR-0001 | PRJ-DS-0009 | broken_reference | target |" in text
    assert text.endswith("| 'PRJ-DS-0009' is not in the register |\n")
    edited = build_report([{**GOOD, "detail": "a|b\\c"}])
    assert "| a\\|b\\\\c |" in report_markdown(edited)


def test_empty_report_says_no_findings():
    report = build_report()
    assert report["total"] == 0
    assert report_markdown(report).count("No findings.") == 2


def test_dataframe_int32_rows_and_nan_blanks():
    links = pd.DataFrame({"row": np.array([0, 1], dtype=np.int32), "source": [np.nan, 1001.0],
                          "target": ["PRJ-DS-0001", "PRJ-DS-0002"],
                          "check": ["missing", "unknown_source"], "field": ["source", "source"],
                          "detail": ["blank", "not in register"]})
    report = build_report(cross_references=links)
    assert [(f["row"], f["source"]) for f in report["cross_references"]] == [(0, None), (1, "1001")]
    assert type(report["cross_references"][0]["row"]) is int


GOOD = {"row": 0, "document": "PRJ-DR-0001", "check": "naming", "field": "document_number",
        "detail": "no match"}


@pytest.mark.parametrize("key,value", [
    ("row", True), ("row", np.bool_(False)), ("row", -1), ("row", 1.5), ("row", float("nan")),
    ("row", None), ("row", "3"), ("row", dt.datetime(2026, 1, 1)), ("row", np.timedelta64(1, "D")),
    ("row", 1j), ("document", True), ("document", 1.5), ("document", dt.date(2026, 1, 1)),
    ("document", np.ma.masked), ("document", b"PRJ"), ("document", 2j),
    ("document", np.timedelta64(1, "D")), ("check", "broken_reference"), ("check", None),
    ("field", np.nan), ("detail", None), ("detail", "  "), ("detail", np.bool_(True))])
def test_bad_finding_values_are_refused(key, value):
    with pytest.raises(ValueError, match=rf"^register finding 0( \(row 0\))?\['{key}'\]"):
        build_report([{**GOOD, key: value}])


INNER = ["PRJ-DR\u00a00002", "PRJ-DR-0001\nRev A", "PRJ-DR\t0002", "PRJ-DR-0002\u200b",
         "PRJ-DR-0002\r\n2", "PRJ\x00"]


@pytest.mark.parametrize("name", INNER)
def test_register_findings_with_inner_non_printable_names_build(name):
    # Review point 1 of #410: check_register keeps inner non-printable text, so the
    # report must take it (raw in the dict and JSON, escaped in the Markdown).
    register = [{"document_number": "PRJ-DR-0001", "status": "IFR"},
                {"document_number": name, "status": "IFR", "due_date": "2026-01-10"},
                {"document_number": "bad name", "status": None}]
    findings = check_register(register, RULES, as_of=dt.date(2026, 2, 1))
    report = build_report(findings)
    assert [(f["row"], f["check"], f["document"]) for f in report["register"]] == [
        (1, "naming", name), (1, "overdue", name), (2, "missing", "bad name"),
        (2, "naming", "bad name")]
    assert report["total"] == 4
    assert report["counts"]["register"] == {"missing": 1, "naming": 2, "revision": 0,
                                            "bad_date": 0, "overdue": 1}
    assert json.loads(report_json(report)) == report
    text = report_markdown(report)
    escaped = repr(name)[1:-1].replace("\\", "\\\\")
    assert f"| 1 | {escaped} | naming | document_number |" in text
    assert all(line.startswith(("|", "#")) or line in ("", "No findings.")
               or line.startswith("Findings:") for line in text.splitlines())


def test_link_findings_with_inner_non_printable_names_build():
    links = [{"row": np.int64(3), "source": "PRJ-DR\u00a00001", "target": "A\nB",
              "check": "missing", "field": "target", "detail": "blank"}]
    report = build_report(cross_references=links)
    assert report["cross_references"][0]["source"] == "PRJ-DR\u00a00001"
    assert "| 3 | PRJ-DR\\\\xa00001 | A\\\\nB | missing |" in report_markdown(report)


LINK = {"row": 0, "source": "A", "target": "B", "check": "missing", "field": "target",
        "detail": "blank"}


@pytest.mark.parametrize("key", ["source", "target"])
@pytest.mark.parametrize("value", [True, np.bool_(True), np.ma.masked, np.timedelta64(1, "D"),
                                   dt.timedelta(1), dt.datetime(2026, 1, 1), 1j, b"A", 1.5])
def test_bad_link_names_are_still_refused(key, value):
    with pytest.raises(ValueError, match=rf"^cross_references finding 0 \(row 0\)\['{key}'\]"):
        build_report(cross_references=[{**LINK, key: value}])


def test_lone_surrogate_name_is_written_as_an_escape(tmp_path):
    report = build_report([{**GOOD, "document": "A\ud800B"}])
    paths = write_report(report, tmp_path)
    assert "| 0 | A\\\\ud800B | naming |" in paths["markdown"].read_text(encoding="utf-8")
    assert json.loads(paths["json"].read_text(encoding="utf-8")) == report


def test_error_names_finding_index_and_register_row():
    with pytest.raises(ValueError, match=r"^register finding 0 \(row 1\)\['document'\]"):
        build_report([{**GOOD, "row": 1, "document": 1.5}])
    with pytest.raises(ValueError, match=r"^cross_references finding 1 \(row 7\)\['check'\]"):
        build_report(cross_references=[
            {"row": 0, "source": "A", "target": "B", "check": "missing", "field": "source",
             "detail": "x"},
            {"row": np.uint8(7), "source": "A", "target": "B", "check": "naming",
             "field": "source", "detail": "x"}])


def test_fully_missing_column_and_bad_tables_are_refused():
    with pytest.raises(ValueError, match="'detail'"):
        build_report(pd.DataFrame([GOOD]).drop(columns="detail"))
    for bad in ("text", GOOD, 5):
        with pytest.raises(ValueError, match="register must be"):
            build_report(bad)
    for title in ("", 5, "a\nb", None):
        with pytest.raises(ValueError, match="title"):
            build_report(title=title)


def test_renderers_recheck_a_hand_edited_report():
    report = build_report([GOOD])
    report["register"][0]["row"] = True
    with pytest.raises(ValueError, match="row"):
        report_json(report)
    with pytest.raises(ValueError, match="report must be a dict"):
        report_markdown([GOOD])


def test_write_report_writes_both_files(tmp_path):
    paths = write_report(_report(), tmp_path, stem="qc_2026.v1")
    assert json.loads(paths["json"].read_text(encoding="utf-8"))["total"] == 3
    assert paths["markdown"].read_bytes().decode("utf-8") == report_markdown(_report())
    for stem in ("", "../x", "a/b", ".hidden", None):
        with pytest.raises(ValueError, match="stem"):
            write_report(_report(), tmp_path, stem=stem)
    with pytest.raises(ValueError, match="does not exist"):
        write_report(_report(), tmp_path / "absent")
    with pytest.raises(ValueError, match="must be a path"):
        write_report(_report(), None)


@pytest.mark.parametrize("render", [report_json, report_markdown])
@pytest.mark.parametrize("section", ["register", "cross_references"])
def test_incomplete_report_is_refused(render, section):
    report = build_report(_report()["register"][:1])
    assert report["total"] == 1
    del report[section]
    with pytest.raises(ValueError, match=section):
        render(report)
