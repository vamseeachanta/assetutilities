# ABOUTME: Synthetic drawing-to-datasheet links for modules.submittal_qc (refs #380):
# ABOUTME: broken and unknown references, blanks, NaN, int32 numbers and refused input types.
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from assetutilities.modules.submittal_qc import check_cross_references

REGISTER = [{"document_number": "PRJ-DR-0001"}, {"document_number": "PRJ-DS-0001"},
            {"document_number": " PRJ-DS-0002 "}, {"document_number": None}]


def _checks(findings):
    return [(f["row"], f["check"], f["field"]) for f in findings]


def test_links_to_registered_documents_pass():
    refs = [{"source": "PRJ-DR-0001", "target": "PRJ-DS-0001"},
            {"source": "PRJ-DR-0001", "target": "PRJ-DS-0002"}]
    assert check_cross_references(REGISTER, refs) == []


def test_broken_unknown_and_blank_links_are_reported():
    refs = pd.DataFrame({"source": ["PRJ-DR-0001", "PRJ-DR-0009", np.nan, "PRJ-DR-0001"],
                         "target": ["PRJ-DS-0003", "PRJ-DS-0001", "PRJ-DS-0001", "  "]})
    findings = check_cross_references(pd.DataFrame(REGISTER), refs)
    assert _checks(findings) == [(0, "broken_reference", "target"),
                                 (1, "unknown_source", "source"),
                                 (2, "missing", "source"),
                                 (3, "missing", "target")]
    assert findings[0]["source"] == "PRJ-DR-0001"
    assert findings[0]["target"] == "PRJ-DS-0003"
    assert findings[2]["source"] is None


def test_matching_is_case_sensitive():
    refs = [{"source": "PRJ-DR-0001", "target": "prj-ds-0001"}]
    assert _checks(check_cross_references(REGISTER, refs)) == [(0, "broken_reference", "target")]


def test_fully_missing_target_column_is_reported_per_row():
    refs = pd.DataFrame({"source": ["PRJ-DR-0001", "PRJ-DR-0001"]})
    assert _checks(check_cross_references(REGISTER, refs)) == [(0, "missing", "target"),
                                                               (1, "missing", "target")]


def test_register_without_the_name_column_is_refused():
    with pytest.raises(ValueError, match="document_number"):
        check_cross_references(pd.DataFrame({"title": ["a"]}), [])


def test_numpy_integer_and_float_promoted_numbers_match_text():
    register = pd.DataFrame({"document_number": [1001.0, np.nan, 2002.0]})  # NaN made it float64
    refs = [{"source": np.int32(1001), "target": "2002"},
            {"source": np.int64(1001), "target": np.uint16(3003)}]
    assert _checks(check_cross_references(register, refs)) == [(1, "broken_reference", "target")]


def test_custom_field_names():
    register = [{"doc": "A-1"}, {"doc": "B-1"}]
    refs = [{"drawing": "A-1", "datasheet": "B-2"}]
    findings = check_cross_references(register, refs, name_field="doc",
                                      source_field="drawing", target_field="datasheet")
    assert _checks(findings) == [(0, "broken_reference", "datasheet")]


@pytest.mark.parametrize("bad", [
    True, np.True_, np.ma.masked, 1 + 2j, dt.datetime(2026, 1, 1), dt.date(2026, 1, 1),
    dt.timedelta(days=1), np.timedelta64(1, "D"), np.datetime64("2026-01-01"),
    10.5, float("inf"), "PRJ-DS\n0001", "PRJ\x00DS", b"PRJ-DS-0001", ["PRJ-DS-0001"], [None],
])
@pytest.mark.parametrize("where", ["register", "source", "target"])
def test_refused_values_name_the_field(bad, where):
    register = [{"document_number": "PRJ-DS-0001"}]
    ref = {"source": "PRJ-DS-0001", "target": "PRJ-DS-0001"}
    if where == "register":
        register = [{"document_number": bad}]
        match = r"register\[0\]\['document_number'\]"
    else:
        ref[where] = bad
        match = rf"references\[0\]\['{where}'\]"
    with pytest.raises(ValueError, match=match):
        check_cross_references(register, [ref])


@pytest.mark.parametrize("blank", [None, np.nan, pd.NA, pd.NaT, np.timedelta64("NaT"), ""])
def test_blank_values_are_missing_not_refused(blank):
    refs = [{"source": blank, "target": "PRJ-DS-0001"}]
    assert _checks(check_cross_references(REGISTER, refs)) == [(0, "missing", "source")]


@pytest.mark.parametrize("register, refs, match", [
    (None, [], "register must be"),
    ("PRJ-DS-0001", [], "register must be"),
    (REGISTER, [("PRJ-DR-0001", "PRJ-DS-0001")], r"references\[0\]"),
    (REGISTER, pd.DataFrame([["a", "b"]], columns=["source", "source"]), "repeated"),
])
def test_malformed_tables_are_refused(register, refs, match):
    with pytest.raises(ValueError, match=match):
        check_cross_references(register, refs)


@pytest.mark.parametrize("field", ["name_field", "source_field", "target_field"])
@pytest.mark.parametrize("bad", [None, 1, True, ""])
def test_field_names_must_be_text(field, bad):
    with pytest.raises(ValueError, match=field):
        check_cross_references(REGISTER, [], **{field: bad})


def test_links_without_columns_still_have_two_ends_per_row():
    findings = check_cross_references(REGISTER, pd.DataFrame(index=[0, 1]))
    assert _checks(findings) == [
        (row, "missing", field) for row in (0, 1) for field in ("source", "target")
    ]
