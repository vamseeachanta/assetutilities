# ABOUTME: Submittal QC report writer: register and cross-reference findings as one
# ABOUTME: JSON and Markdown report with counts per check. Fourth slice of #380.
"""Write the findings of :func:`check_register` and :func:`check_cross_references`.

:func:`build_report` takes the two finding lists (each a list of dicts or a
pandas DataFrame, as the checks return them) and returns a plain dict:
``title``, ``total``, ``counts`` (per section, findings per check) and the
``register`` and ``cross_references`` findings themselves, in input order.
:func:`report_json` and :func:`report_markdown` render it, and
:func:`write_report` writes ``<stem>.json`` and ``<stem>.md`` to a directory.

Accepted values: ``row`` is a whole number of zero or more (NumPy integers and
whole floats too); ``check`` is one the matching check produces; ``field`` and
``detail`` are non-blank printable text or a whole number (as a column name or
count); ``document``, ``source`` and ``target`` are text, a whole number or blank
(None, NaN, NaT, pd.NA). Their text may hold inner non-printable characters
(NBSP, tab, newline, zero-width space), since :func:`check_register` reports
such document numbers: the dict and the JSON keep them as they are (JSON escapes
them) and the Markdown writes them as Python escapes such as ``\\xa0``, so a
table row never breaks. Booleans, NumPy booleans, complex numbers, dates,
durations, NumPy masked entries, bytes, other floats and other types raise
``ValueError`` naming the section, the finding's position and ``row``, and the
key (``register finding 0 (row 1)['document']``). The report dict is checked
again by each renderer, so a hand-edited one is refused the same way.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from assetutilities.calculations._checks import require_non_negative
from assetutilities.modules.submittal_qc.cross_references import _document, _rows

CHECKS = {
    "register": ("missing", "naming", "revision", "bad_date", "overdue"),
    "cross_references": ("missing", "unknown_source", "broken_reference"),
}
_NAMES = {"register": ("document",), "cross_references": ("source", "target")}
_COLUMNS = {"register": ("row", "document", "check", "field", "detail"),
            "cross_references": ("row", "source", "target", "check", "field", "detail")}
_STEM = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def _text(where: str, value: Any) -> str:
    text = _document(where, value)
    if text is None:
        raise ValueError(f"{where} is blank")
    return text


def _finding(section: str, i: int, finding: Any) -> dict[str, Any]:
    where = f"{section} finding {i}"
    row = require_non_negative(f"{where}['row']", finding.get("row"))
    if not row.is_integer():
        raise ValueError(f"{where}['row'] must be a whole number, got {finding.get('row')!r}")
    out: dict[str, Any] = {"row": int(row)}
    where = f"{where} (row {out['row']})"
    for key in _NAMES[section]:
        out[key] = _document(f"{where}[{key!r}]", finding.get(key), printable=False)
    for key in ("check", "field", "detail"):
        out[key] = _text(f"{where}[{key!r}]", finding.get(key))
    if out["check"] not in CHECKS[section]:
        raise ValueError(f"{where}['check'] must be one of {CHECKS[section]}, got {out['check']!r}")
    return out


def build_report(register: Any = (), cross_references: Any = (), *,
                 title: str = "Submittal QC report") -> dict[str, Any]:
    """Return the checked findings with counts per check, as a JSON-ready dict."""
    if not isinstance(title, str):
        raise ValueError(f"title must be text, got {title!r}")
    report: dict[str, Any] = {"title": _text("title", title), "total": 0, "counts": {}}
    for section, table in (("register", register), ("cross_references", cross_references)):
        rows = _rows(table, section, list(_COLUMNS[section]))
        findings = [_finding(section, i, f) for i, f in enumerate(rows)]
        report["counts"][section] = {c: sum(f["check"] == c for f in findings)
                                     for c in CHECKS[section]}
        report["total"] += len(findings)
        report[section] = findings
    return report


def _checked(report: Any) -> dict[str, Any]:
    if not isinstance(report, dict):
        raise ValueError(f"report must be a dict from build_report, got {report!r}")
    for section in CHECKS:
        if section not in report:
            raise ValueError(f"report is missing {section}")
    return build_report(report["register"], report["cross_references"], title=report.get("title"))


def report_json(report: dict[str, Any]) -> str:
    """The report as indented JSON text ending in a newline."""
    return json.dumps(_checked(report), indent=2, allow_nan=False) + "\n"


def _cell(value: Any) -> str:
    """Markdown cell text: non-printable characters as Python escapes, then ``\\`` and ``|``."""
    if value is None:
        return ""
    text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))
    return text.replace("\\", "\\\\").replace("|", "\\|")


def report_markdown(report: dict[str, Any]) -> str:
    """The report as Markdown: a count table, then one findings table per section."""
    report = _checked(report)
    lines = [f"# {_cell(report['title'])}", "", f"Findings: {report['total']}", "",
             "| Section | Check | Count |", "| --- | --- | ---: |"]
    for section, counts in report["counts"].items():
        lines += [f"| {section} | {check} | {n} |" for check, n in counts.items()]
    for section, columns in _COLUMNS.items():
        lines += ["", f"## {section}", ""]
        if not report[section]:
            lines.append("No findings.")
            continue
        lines += ["| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)]
        lines += ["| " + " | ".join(_cell(f[c]) for c in columns) + " |" for f in report[section]]
    return "\n".join(lines) + "\n"


def write_report(report: dict[str, Any], directory: Any, *,
                 stem: str = "submittal_qc") -> dict[str, Path]:
    """Write ``<stem>.json`` and ``<stem>.md`` into an existing ``directory``."""
    if not isinstance(stem, str) or not _STEM.fullmatch(stem):
        raise ValueError(f"stem must be a plain file name (letters, digits, _ . -), got {stem!r}")
    if not isinstance(directory, (str, os.PathLike)):
        raise ValueError(f"directory must be a path, got {directory!r}")
    folder = Path(directory)
    if not folder.is_dir():
        raise ValueError(f"directory {str(folder)!r} does not exist")
    texts = {"json": report_json(report), "markdown": report_markdown(report)}
    paths = {"json": folder / f"{stem}.json", "markdown": folder / f"{stem}.md"}
    for kind, path in paths.items():
        path.write_text(texts[kind], encoding="utf-8", newline="\n")
    return paths
