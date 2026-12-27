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
"""
from __future__ import annotations

import datetime as dt
import numbers
import re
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
    if isinstance(value, numbers.Integral):
        return str(int(value))
    if isinstance(value, numbers.Real) and float(value).is_integer():
        return str(int(value))
    return str(value).strip()


def _date(value: Any) -> dt.date:
    if isinstance(value, np.datetime64):
        value = pd.Timestamp(value)
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        return dt.datetime.fromisoformat(value.strip()).date()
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

    rows = register.to_dict("records") if isinstance(register, pd.DataFrame) else list(register)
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
