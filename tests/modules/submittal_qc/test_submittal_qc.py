# ABOUTME: Synthetic transmittal registers for modules.submittal_qc (refs #380):
# ABOUTME: naming, revision, missing metadata and overdue checks, incl. NaN and int32 inputs.
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from assetutilities.modules.submittal_qc import check_register

# A synthetic ISO 19650-style container name: project-originator-volume-level-type-role-number.
RULES = {
    "name_pattern": r"[A-Z0-9]{3,6}-[A-Z0-9]{3,6}-[A-Z0-9]{2}-[A-Z0-9]{2}-[A-Z]{2}-[A-Z]-\d{4}",
    "revision_pattern": r"[PC]\d{2}",
    "mandatory": ["document_number", "revision", "status"],
    "closed_statuses": ["A", "Closed"],
}
AS_OF = dt.date(2026, 12, 1)


def _checks(findings):
    return [(f["row"], f["check"], f["field"]) for f in findings]


@pytest.mark.parametrize("field", ["due_field", "status_field", "name_field", "revision_field"])
@pytest.mark.parametrize("value", [None, "", "  ", 1])
def test_invalid_column_name_is_refused(field, value):
    rows = [{"document_number": "D1", "due_date": "2026-11-30", "status": "open"}]
    with pytest.raises(ValueError, match=field):
        check_register(rows, {field: value}, as_of=AS_OF)


@pytest.mark.parametrize("register", ["", [None], {}])
def test_invalid_register_is_refused(register):
    with pytest.raises(ValueError, match="register"):
        check_register(register, {"mandatory": ["title"]}, as_of=AS_OF)


def test_clean_register_has_no_findings():
    rows = [{"document_number": "PRJ-ABC-ZZ-01-DR-A-0001", "revision": "P01",
             "status": "S2", "due_date": "2026-12-15"}]
    assert check_register(rows, RULES, as_of=AS_OF) == []


def test_each_defect_is_reported_once():
    rows = [
        {"document_number": "PRJ-ABC-ZZ-01-DR-A-001", "revision": "P01", "status": "S2"},
        {"document_number": "PRJ-ABC-ZZ-01-DR-A-0002", "revision": "X1", "status": "S2"},
        {"document_number": "PRJ-ABC-ZZ-01-DR-A-0003", "revision": "C01", "status": " ",
         "due_date": "2026-11-30"},
        {"document_number": "PRJ-ABC-ZZ-01-DR-A-0004", "revision": "C01", "status": "closed",
         "due_date": "2026-11-30"},
        {"document_number": "PRJ-ABC-ZZ-01-DR-A-0005", "revision": "C02", "status": "S4",
         "due_date": dt.date(2026, 12, 1)},
    ]
    assert _checks(check_register(rows, RULES, as_of=AS_OF)) == [
        (0, "naming", "document_number"),
        (1, "revision", "revision"),
        (2, "missing", "status"),
        (2, "overdue", "due_date"),
    ]


def test_dataframe_with_nan_and_a_fully_missing_column():
    df = pd.DataFrame({"document_number": ["PRJ-ABC-ZZ-01-DR-A-0001", np.nan],
                       "revision": ["P01", "P02"]})
    found = _checks(check_register(df, RULES, as_of=AS_OF))
    assert found == [(0, "missing", "status"), (1, "missing", "document_number"),
                     (1, "missing", "status")]


def test_numpy_integer_revision_and_timestamp_due_date():
    rules = dict(RULES, revision_pattern=r"\d+")
    df = pd.DataFrame({"document_number": ["PRJ-ABC-ZZ-01-DR-A-0001"],
                       "revision": np.array([3], dtype=np.int32), "status": ["S1"],
                       "due_date": [pd.Timestamp("2026-11-01 08:00")]})
    findings = check_register(df, rules, as_of=AS_OF)
    assert _checks(findings) == [(0, "overdue", "due_date")]
    assert findings[0]["document"] == "PRJ-ABC-ZZ-01-DR-A-0001"


def test_numpy_datetime64_due_date_and_nat():
    rows = [{"document_number": "D1", "status": "S1", "due_date": np.datetime64("2026-11-30")},
            {"document_number": "D2", "status": "S1", "due_date": np.datetime64("NaT")}]
    rules = {"closed_statuses": []}
    assert _checks(check_register(rows, rules, as_of=AS_OF)) == [(0, "overdue", "due_date")]


def test_nan_due_date_is_not_overdue_and_bad_date_is_named():
    rows = [{"document_number": "PRJ-ABC-ZZ-01-DR-A-0001", "revision": "P01",
             "status": "S1", "due_date": float("nan")},
            {"document_number": "PRJ-ABC-ZZ-01-DR-A-0002", "revision": "P01",
             "status": "S1", "due_date": "31/11/2026"}]
    assert _checks(check_register(rows, RULES, as_of=AS_OF)) == [(1, "bad_date", "due_date")]


def test_partial_name_match_is_a_violation():
    rows = [{"document_number": "XPRJ-ABC-ZZ-01-DR-A-0001x", "revision": "P01", "status": "S1"}]
    assert _checks(check_register(rows, RULES, as_of=AS_OF)) == [(0, "naming", "document_number")]


def test_bad_rules_raise_naming_the_key():
    with pytest.raises(ValueError, match="name_pattern"):
        check_register([], {"name_pattern": "("}, as_of=AS_OF)
    with pytest.raises(ValueError, match="mandatory"):
        check_register([], {"mandatory": "status"}, as_of=AS_OF)
