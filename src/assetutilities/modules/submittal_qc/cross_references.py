# ABOUTME: Drawing-to-datasheet cross-reference QC: links whose source or target is not
# ABOUTME: in the document register, and blank link ends. Third slice of #380.
"""Check document cross-references against a document register.

:func:`check_cross_references` takes the register and the list of links (for
example drawing to datasheet), each as a pandas DataFrame or a list of dicts.
Each link row names a ``source`` and a ``target`` document number; the
register's ``document_number`` column lists the documents that exist. Each
finding is a dict with ``row`` (0-based link position), ``source``,
``target``, ``check``, ``field`` and ``detail``:

- ``missing``: the link end is absent, None, NaN, NaT, pd.NA or blank text, so a
  column missing from the links is reported for every row;
- ``unknown_source``: the source document is not in the register;
- ``broken_reference``: the target document is not in the register.

A document number is text (compared exactly, case-sensitive, after stripping
outer spaces) or a whole number, incl. NumPy integers and whole floats such as
the 1001.0 pandas makes from an integer column with a NaN; 1001 matches "1001".
Blank register entries are skipped (:func:`check_register` reports them).
Booleans, complex numbers, dates, durations, NumPy masked entries, other
floats, text with non-printable characters (such as a newline) and any other
type raise ``ValueError`` naming the table, row and field. A register with no
``document_number`` at all and a DataFrame with a repeated checked column are
refused too.
"""
from __future__ import annotations

import math
import numbers
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd


def _rows(table: Any, label: str, fields: list[str]) -> list[Mapping[str, Any]]:
    if isinstance(table, pd.DataFrame):
        repeated = sorted({c for c in table.columns[table.columns.duplicated()] if c in fields})
        if repeated:
            raise ValueError(f"{label} has repeated column(s) {repeated}")
        if not len(table.columns):
            return [{} for _ in table.index]
        return table.to_dict("records")
    if isinstance(table, (str, bytes, Mapping)) or not isinstance(table, Iterable):
        raise ValueError(f"{label} must be a DataFrame or a list of dicts, got {table!r}")
    rows = list(table)
    for i, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"{label}[{i}] must be a dict, got {row!r}")
    return rows


def _document(where: str, value: Any, *, printable: bool = True) -> str | None:
    """Document number as text, None when blank; refuse anything else.

    ``printable=False`` keeps inner non-printable characters (NBSP, tab, newline,
    zero-width space) instead of refusing them, for text that only has to be shown.
    """
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, str):
        text = value.strip()
        if printable and not text.isprintable():
            raise ValueError(f"{where} has non-printable characters: {value!r}")
        return text or None
    kind = getattr(getattr(value, "dtype", None), "kind", None)
    if kind in ("m", "M") and np.isnat(value):
        return None
    integer = isinstance(value, numbers.Integral) and not isinstance(value, bool)
    if integer and kind not in ("b", "m", "M"):  # NumPy bool and timedelta64 are excluded
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        if math.isnan(value):
            return None
        if math.isfinite(value) and float(value).is_integer():
            return str(int(value))
    raise ValueError(f"{where} must be text or a whole number, got {value!r}")


def check_cross_references(register: Any, references: Any, *,
                           name_field: str = "document_number", source_field: str = "source",
                           target_field: str = "target") -> list[dict[str, Any]]:
    """Return every missing, unknown-source or broken link in ``references``, in row order."""
    for key, value in (("name_field", name_field), ("source_field", source_field),
                       ("target_field", target_field)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must be a non-empty column name, got {value!r}")
    register_rows = _rows(register, "register", [name_field])
    if register_rows and not any(name_field in row for row in register_rows):
        raise ValueError(f"register has no {name_field!r} column")
    known = {_document(f"register[{i}][{name_field!r}]", row.get(name_field))
             for i, row in enumerate(register_rows)}

    findings: list[dict[str, Any]] = []
    for i, row in enumerate(_rows(references, "references", [source_field, target_field])):
        source = _document(f"references[{i}][{source_field!r}]", row.get(source_field))
        target = _document(f"references[{i}][{target_field!r}]", row.get(target_field))
        for check, field, doc in (("unknown_source", source_field, source),
                                  ("broken_reference", target_field, target)):
            if doc is None:
                check, detail = "missing", f"link field {field!r} is blank"
            elif doc in known:
                continue
            else:
                detail = f"{doc!r} is not in the register"
            findings.append({"row": i, "source": source, "target": target,
                             "check": check, "field": field, "detail": detail})
    return findings
