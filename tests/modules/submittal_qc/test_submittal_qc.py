# ABOUTME: Synthetic transmittal registers for modules.submittal_qc (refs #380):
# ABOUTME: naming, revision, missing metadata and overdue checks, incl. NaN and int32 inputs.
import datetime as dt
import warnings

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


# Follow-up to #396 (after-merge read). AS_OF 2026-12-01 is day 335 of 2026:
# January to October hold 31+28+31+30+31+30+31+31+30+31 = 304 days (2026 is not a leap year),
# so day 334 is 30 November and day 335 is 1 December.


@pytest.mark.parametrize("order", [1, -1])
def test_duplicate_due_column_is_rejected_in_either_order(order):
    df = pd.DataFrame([["2026-11-30", "2026-12-15"]], columns=["due_date"] * 2)
    with pytest.raises(ValueError, match=r"duplicate.*'due_date'"):
        check_register(df.iloc[:, ::order], {}, as_of=AS_OF)


def test_duplicate_mandatory_column_is_named_even_when_all_nan():
    df = pd.DataFrame([[np.nan, np.nan, "D1"]], columns=["status", "status", "document_number"])
    with pytest.raises(ValueError, match=r"\['status'\]"):
        check_register(df, {"mandatory": ["status"]}, as_of=AS_OF)


def test_duplicate_unchecked_column_is_ignored_and_missing_column_still_reported():
    df = pd.DataFrame([["x", "y", "2026-11-30"], ["x", "y", np.nan]],
                      columns=["note", "note", "due_date"])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        found = _checks(check_register(df, {"mandatory": ["status"]}, as_of=AS_OF))
    assert found == [(0, "missing", "status"), (0, "overdue", "due_date"),
                     (1, "missing", "status")]


@pytest.mark.parametrize("text", [
    "2026-12-15X08:00",          # separator must be T, t or one space
    "2026-12-15T08:00+01:99",    # offset minutes run 00-59
    "2026-12-15T08:60",          # minutes run 00-59
    "2026-12-15T24:00",          # hours run 00-23
    "2026-12-15T08:00+0100",     # extended time with a basic offset
    "2026-366",                  # 2026 has 365 days
    "2026-000",
    "2026-W54-1",
    "2025-W53-1",                # 1 Jan 2025 is a Wednesday, so 2025 has 52 ISO weeks
    "2026-11-31",
    "\uff12\uff10\uff12\uff16-11-30",  # full-width digits
    "26-11-30",
    "2026-1-30",
])
def test_malformed_date_text_is_bad_date(text):
    rows = [{"document_number": "D1", "status": "S1", "due_date": text}]
    assert _checks(check_register(rows, {}, as_of=AS_OF)) == [(0, "bad_date", "due_date")]


@pytest.mark.parametrize("text", [
    "2026-12-15T08:00:60Z",        # 15 Dec is after the cutoff, so overdue cannot catch it
    "20261215T080060Z",
    "2026-11-30t23:59:60z",        # no leap second since 2016 (IERS Bulletin C 72)
    "2016-12-31T23:59:60",         # no offset: the UTC instant cannot be checked
    "2016-12-31T23:59:60+01:00",   # 22:59:60 UTC
    "2017-01-01T05:29:60+05:00",   # 00:29:60 UTC on 1 Jan 2017
    "2016-12-30T23:59:60Z",        # the day before the leap second
    "2016-12-31T23:58:60Z",
])
def test_second_60_outside_a_real_leap_second_is_bad_date(text):
    rows = [{"document_number": "D1", "status": "S1", "due_date": text}]
    assert _checks(check_register(rows, {}, as_of=AS_OF)) == [(0, "bad_date", "due_date")]


@pytest.mark.parametrize("text", [
    "0001-01-01T00:59:60+01:00",   # 00:59:59 - 1:00 = 23:59:59 on 31 Dec of year 0
    "9999-12-31T23:59:60-01:00",   # 23:59:59 + 1:00 = 00:59:59 on 1 Jan of year 10000
    "00010101T005960+01",
])
def test_leap_second_offset_past_the_year_range_is_bad_date_not_a_crash(text):
    rows = [{"due_date": text}, {"due_date": "2026-11-30"}]
    assert _checks(check_register(rows, {}, as_of=AS_OF)) == [
        (0, "bad_date", "due_date"), (1, "overdue", "due_date")]
    frame = pd.DataFrame({"document_number": [np.int32(7), np.nan, "D3"],
                          "due_date": [text, np.nan, "2026-11-30"]})
    assert _checks(check_register(frame, {}, as_of=AS_OF)) == [
        (0, "bad_date", "due_date"), (2, "overdue", "due_date")]


@pytest.mark.parametrize("text, overdue", [
    ("2026-334", True),                          # ordinal: 30 November
    ("2026-335", False),                         # ordinal: 1 December, the cutoff
    ("2026334", True),                           # basic ordinal
    ("2024-366", True),                          # 2024 is a leap year: 31 December 2024
    ("2026-W49-1", True),                        # week 49 Monday: 29 Dec 2025 + 48*7 days = 30 Nov
    ("2026-W49-2", False),                       # week 49 Tuesday: 1 December
    ("2026-W53-1", False),                       # 1 Jan 2026 is a Thursday, so week 53 exists: 28 Dec
    ("20261130", True),
    ("20261130T0800Z", True),
    ("2026-11-30 08:00", True),                  # RFC 3339 section 5.6 allows a space
    ("2026-11-30t23:59:59z", True),              # lower-case t and z
    ("2016-12-31T23:59:60Z", True),              # IERS Bulletin C 52 leap second
    ("2017-01-01T05:29:60+05:30", True),         # same instant: 05:29:60 - 5:30 = 23:59:60 UTC
    ("2016-12-31T18:59:60-05:00", True),         # same instant: 18:59:60 + 5:00 = 23:59:60 UTC
    ("20161231T235960Z", True),                  # basic form
    ("1972-06-30T23:59:60.5Z", True),            # first leap second, mid-second
    ("2026-11-30T08:00:00.123456789+05:30", True),
    ("2026-11-30T08:00:00,5-03:00", True),       # ISO 8601 decimal comma
    ("2026-11-30T08", True),                     # reduced precision: hour only
    ("2026-12-01T00:30+14:00", False),           # the written (local) date counts
    (" 2026-11-30 ", True),
])
def test_valid_iso_8601_date_text(text, overdue):
    rows = [{"document_number": "D1", "status": "S1", "due_date": text}]
    expected = [(0, "overdue", "due_date")] if overdue else []
    assert _checks(check_register(rows, {}, as_of=AS_OF)) == expected


def test_dataframe_without_any_checked_column_keeps_every_row():
    df = pd.DataFrame({"note": ["a", "b"]})
    found = _checks(check_register(df, {"mandatory": ["status"]}, as_of=AS_OF))
    assert found == [(0, "missing", "status"), (1, "missing", "status")]


def test_boolean_revisions_fail_a_digits_only_rule():
    rows = [{"revision": True}, {"revision": False}, {"revision": np.bool_(True)}]
    found = check_register(rows, {"revision_pattern": r"\d+"}, as_of=AS_OF)
    assert _checks(found) == [(0, "revision", "revision"), (1, "revision", "revision"),
                              (2, "revision", "revision")]
    assert [f["detail"].split()[0] for f in found] == ["'True'", "'False'", "'True'"]


def test_boolean_column_in_a_dataframe_with_nan_and_numpy_integers():
    df = pd.DataFrame({"revision": pd.array([True, None], dtype="boolean")})
    found = _checks(check_register(df, {"revision_pattern": r"\d+"}, as_of=AS_OF))
    assert found == [(0, "revision", "revision")]
    numbers = [{"revision": np.int64(3)}, {"revision": np.uint8(7)}, {"revision": 3.0},
               {"revision": np.float32(4.0)}, {"revision": 3.5}]
    found = check_register(numbers, {"revision_pattern": r"\d+"}, as_of=AS_OF)
    assert [(f["row"], f["detail"].split()[0]) for f in found] == [(4, "'3.5'")]


def test_multiindex_and_nan_column_labels_do_not_crash():
    df = pd.DataFrame([[1, 2]], columns=pd.MultiIndex.from_tuples([("a", "status"), ("a", "x")]))
    assert _checks(check_register(df, {"mandatory": ["status"]}, as_of=AS_OF)) == [
        (0, "missing", "status")]
    df = pd.DataFrame([["S1", 2, 3]], columns=["status", np.nan, np.nan])
    assert check_register(df, {"mandatory": ["status"]}, as_of=AS_OF) == []
