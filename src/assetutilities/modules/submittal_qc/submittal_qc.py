# ABOUTME: Transmittal register QC: naming and revision rules, missing mandatory
# ABOUTME: metadata and overdue deliverables. Second slice of #380.
"""Check a transmittal / document register against project rules.

:func:`check_register` takes the register as a pandas DataFrame or a list of
dicts (one per document) and a rules mapping, as read from a project YAML:

- ``name_pattern``: regex the whole document number must match;
- ``revision_pattern``: regex the whole revision code must match;
- ``mandatory``: list of fields that must be present and not blank;
- ``closed_statuses``: statuses (case-insensitive) that are never overdue;
- ``name_field``, ``revision_field``, ``status_field``, ``due_field``: column
  names, by default ``document_number``, ``revision``, ``status``, ``due_date``.

Each finding is a dict with ``row`` (0-based position), ``document``,
``check`` (``missing``, ``naming``, ``revision``, ``bad_date`` or ``overdue``),
``field`` and ``detail``. Missing means absent, None, NaN/NaT or blank text, so a
column missing from the register is reported for every row when mandatory.
A due date is a date, datetime, pandas Timestamp, NumPy datetime64 or ISO 8601 text; a document
is overdue when its due date is before ``as_of`` and its status is not closed.
ISO 8601 text is a calendar (``2026-11-30``), ordinal (``2026-334``) or week
(``2026-W49-1``) date, in extended or basic form, optionally followed by ``T``,
``t`` or one space (RFC 3339 section 5.6) and a time ``hh[:mm[:ss[.f]]]`` with an
optional ``Z``, ``+hh[:mm]`` or ``-hh[:mm]`` offset in the same form; the date as
written counts. Hours run 00-23, minutes 00-59 and seconds 00-59; second 60 is
accepted only with an offset and only at a real leap second, 23:59:60 UTC on a day
listed by IERS Bulletin C (e.g. ``2016-12-31T23:59:60Z`` or its equivalent
``2017-01-01T05:29:60+05:30``). Anything else is ``bad_date``.
A DataFrame with a repeated checked column is rejected with a ``ValueError``.
Booleans are text ``True``/``False``, never the digits 1 and 0.
"""
from __future__ import annotations

import calendar
import datetime as dt
import numbers
import re
from collections import Counter
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

from assetutilities.modules.submittal_qc.cross_references import _rows


def _blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _text(value: Any) -> str:
    """Field value as text; integral numbers (incl. NumPy int32, 3.0) without a decimal point."""
    if isinstance(value, (bool, np.bool_)):  # bool is an Integral: keep True/False, not 1/0
        return str(bool(value))
    if isinstance(value, numbers.Integral):
        return str(int(value))
    if isinstance(value, numbers.Real) and float(value).is_integer():
        return str(int(value))
    return str(value).strip()


_ISO_EXTENDED = re.compile(
    r"(?P<y>[0-9]{4})-(?:(?P<m>[0-9]{2})-(?P<d>[0-9]{2})|(?P<o>[0-9]{3})"
    r"|W(?P<w>[0-9]{2})-(?P<wd>[1-7]))"
    r"(?:[Tt ](?P<H>[01][0-9]|2[0-3])(?::(?P<M>[0-5][0-9])"
    r"(?::(?P<S>[0-5][0-9]|60)(?:[.,][0-9]+)?)?)?"
    r"(?P<z>[Zz]|(?P<sign>[+-])(?P<zh>[01][0-9]|2[0-3])(?::(?P<zm>[0-5][0-9]))?)?)?", re.ASCII)
_ISO_BASIC = re.compile(
    r"(?P<y>[0-9]{4})(?:(?P<m>[0-9]{2})(?P<d>[0-9]{2})|(?P<o>[0-9]{3})"
    r"|W(?P<w>[0-9]{2})(?P<wd>[1-7]))"
    r"(?:[Tt ](?P<H>[01][0-9]|2[0-3])(?:(?P<M>[0-5][0-9])"
    r"(?:(?P<S>[0-5][0-9]|60)(?:[.,][0-9]+)?)?)?"
    r"(?P<z>[Zz]|(?P<sign>[+-])(?P<zh>[01][0-9]|2[0-3])(?:(?P<zm>[0-5][0-9]))?)?)?", re.ASCII)

# UTC days that ended in an inserted leap second (23:59:60 UTC), per IERS Bulletin C.
# 27 in all (TAI-UTC 10 s -> 37 s); Bulletin C 72 announces none after 2016-12-31.
_LEAP_SECOND_DAYS = frozenset(dt.date.fromisoformat(d) for d in (
    "1972-06-30", "1972-12-31", "1973-12-31", "1974-12-31", "1975-12-31", "1976-12-31",
    "1977-12-31", "1978-12-31", "1979-12-31", "1981-06-30", "1982-06-30", "1983-06-30",
    "1985-06-30", "1987-12-31", "1989-12-31", "1990-12-31", "1992-06-30", "1993-06-30",
    "1994-06-30", "1995-12-31", "1997-06-30", "1998-12-31", "2005-12-31", "2008-12-31",
    "2012-06-30", "2015-06-30", "2016-12-31"))


def _check_leap_second(match: re.Match, day: dt.date, text: str) -> None:
    """Second 60 is valid only at a real leap second: 23:59:60 UTC after applying the offset."""
    if match["S"] != "60":
        return
    if match["z"] is None:
        raise ValueError(f"second 60 needs a UTC offset to be checked: {text!r}")
    offset = 0
    if match["sign"] is not None:
        offset = int(match["zh"]) * 60 + int(match["zm"] or 0)
        offset = -offset if match["sign"] == "-" else offset
    try:  # an offset can push the instant out of years 1-9999: no leap second there
        utc = dt.datetime.combine(day, dt.time(int(match["H"]), int(match["M"]), 59)) \
            - dt.timedelta(minutes=offset)
    except OverflowError as exc:
        raise ValueError(f"no leap second at {text!r}: UTC instant out of range") from exc
    if (utc.hour, utc.minute) != (23, 59) or utc.date() not in _LEAP_SECOND_DAYS:
        raise ValueError(f"no leap second at {text!r}")


def _iso_date(text: str) -> dt.date:
    """Calendar date of ISO 8601 text, validated in full (incl. any leap second) before conversion."""
    match = _ISO_EXTENDED.fullmatch(text) or _ISO_BASIC.fullmatch(text)
    if match is None:
        raise ValueError(f"not ISO 8601: {text!r}")
    year = int(match["y"])
    if match["o"] is not None:
        day = int(match["o"])
        if not 1 <= day <= (366 if calendar.isleap(year) else 365):
            raise ValueError(f"day {day} is not in {year}")
        date = dt.date(year, 1, 1) + dt.timedelta(days=day - 1)
    elif match["w"] is not None:
        date = dt.date.fromisocalendar(year, int(match["w"]), int(match["wd"]))
    else:
        date = dt.date(year, int(match["m"]), int(match["d"]))
    _check_leap_second(match, date, text)
    return date


def _date(value: Any) -> dt.date:
    if isinstance(value, np.datetime64):
        value = pd.Timestamp(value)
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        return _iso_date(value.strip())
    raise ValueError(f"not a date: {value!r}")


def _pattern(rules: Mapping[str, Any], key: str) -> re.Pattern | None:
    if rules.get(key) is None:
        return None
    try:
        return re.compile(str(rules[key]))
    except re.error as exc:
        raise ValueError(f"rules[{key!r}] is not a valid regex: {exc}") from exc


def _names(rules: Mapping[str, Any], key: str) -> list[str]:
    value = rules.get(key, [])
    if isinstance(value, str) or not isinstance(value, Iterable):
        raise ValueError(f"rules[{key!r}] must be a list of names, got {value!r}")
    return [str(v) for v in value]


def _records(register: Any, checked: set) -> list:
    """Rows as dicts; a DataFrame keeps only the checked columns, each of which must be unique."""
    if not isinstance(register, pd.DataFrame):
        return list(register)
    counts = Counter(register.columns)
    repeated = sorted(str(c) for c, n in counts.items() if n > 1 and c in checked)
    if repeated:
        raise ValueError(f"register has duplicate checked columns {repeated}; "
                         "rename or drop them so each row has one value per field")
    keep = [i for i, c in enumerate(register.columns) if c in checked]
    if not keep:  # to_dict would drop every row; mandatory checks still need them
        return [{} for _ in range(len(register))]
    return register.iloc[:, keep].to_dict("records")


def check_register(register: Any, rules: Mapping[str, Any], *,
                   as_of: dt.date) -> list[dict[str, Any]]:
    """Return every rule violation in ``register``, in row order."""
    if not isinstance(register, pd.DataFrame):
        register = _rows(register, "register", [])
    for key in ("name_field", "revision_field", "status_field", "due_field"):
        if key in rules and (not isinstance(rules[key], str) or not rules[key].strip()):
            raise ValueError(f"{key} must be a non-empty column name")
    name_re = _pattern(rules, "name_pattern")
    rev_re = _pattern(rules, "revision_pattern")
    mandatory = _names(rules, "mandatory")
    closed = {s.strip().casefold() for s in _names(rules, "closed_statuses")}
    name_f = rules.get("name_field", "document_number")
    rev_f = rules.get("revision_field", "revision")
    status_f = rules.get("status_field", "status")
    due_f = rules.get("due_field", "due_date")
    as_of = _date(as_of)

    rows = _records(register, {name_f, rev_f, status_f, due_f, *mandatory})
    findings: list[dict[str, Any]] = []
    for i, row in enumerate(rows):
        doc = None if _blank(row.get(name_f)) else _text(row[name_f])

        def add(check: str, field: str, detail: str) -> None:
            findings.append({"row": i, "document": doc, "check": check,
                             "field": field, "detail": detail})

        for field in mandatory:
            if _blank(row.get(field)):
                add("missing", field, f"mandatory field {field!r} is blank")
        for check, field, regex in (("naming", name_f, name_re), ("revision", rev_f, rev_re)):
            value = row.get(field)
            if regex is not None and not _blank(value) and not regex.fullmatch(_text(value)):
                add(check, field, f"{_text(value)!r} does not match {regex.pattern!r}")
        due = row.get(due_f)
        if _blank(due):
            continue
        try:
            due_date = _date(due)
        except ValueError:
            add("bad_date", due_f, f"{due!r} is not an ISO 8601 date")
            continue
        status = "" if _blank(row.get(status_f)) else _text(row[status_f]).casefold()
        if due_date < as_of and status not in closed:
            add("overdue", due_f, f"due {due_date.isoformat()}, status {status or 'blank'!r}")
    return findings
