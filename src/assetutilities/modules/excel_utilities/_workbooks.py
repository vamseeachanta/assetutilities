"""Workbook operations shared by both Excel routers."""

import os
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.formula import Tokenizer
from openpyxl.utils import column_index_from_string, range_boundaries
from openpyxl.worksheet.worksheet import Worksheet

from assetutilities.devtools._validation import _blank


@contextmanager
def _staged_output(target):
    """Publish a finished file at a nonblank text or text path-like target."""
    if isinstance(target, os.PathLike):
        target = os.fspath(target)
    if _blank(target) or "\x00" in target:
        raise ValueError("Expected a nonblank output path")
    target = Path(target)
    with TemporaryDirectory(dir=target.parent) as folder:
        staged = Path(folder) / target.name
        yield staged
        staged.replace(target)


def _sheet_name(names, name):
    """Resolve a nonblank text name against the workbook's sheet names.

    Excel compares sheet names without regard to case, so ``loads`` is the
    ``Loads`` sheet. Writing a new ``loads1`` beside it would leave the
    referenced readings stale.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"sheet name must be non-empty text, got {name!r}")
    matches = [n for n in names if n.casefold() == name.casefold()]
    if len(matches) > 1:
        raise ValueError(f"sheet name {name!r} matches several sheets: {matches}")
    return matches[0] if matches else name


def _formula_ranges(sheet: Worksheet):
    """Yield static references to an openpyxl worksheet in its parent workbook.

    Refuse dependencies that cannot be bounded by static cell references.
    Charts and conditional formatting can read cells on any worksheet.
    """
    if not isinstance(sheet, Worksheet):
        raise ValueError("Expected an openpyxl worksheet")
    book = sheet.parent
    target = sheet.title.casefold()
    # A local name shadows a workbook name. Expand each used definition once
    # so aliases and cycles need no recursion or formula evaluation.
    tables = {key.casefold(): ref for key, ref in sheet.tables.items()}
    names = {(None, key.casefold()): v.attr_text for key, v in book.defined_names.items()}
    pending = []
    # Cell formulas alone cannot establish what these workbook features read.
    if book.chartsheets:
        raise ValueError("Cannot verify chartsheet references")
    for ws in book.worksheets:
        if ws._charts:
            raise ValueError(f"Cannot verify chart references on {ws.title}")
        if ws.conditional_formatting:
            raise ValueError(f"Cannot verify conditional formatting on {ws.title}")
        scope = ws.title.casefold()
        for key, definition in ws.defined_names.items():
            names[scope, key.casefold()] = definition.attr_text
        for cell in ws._cells.values():
            if cell.data_type == "f":
                pending.append((scope, getattr(cell.value, "text", cell.value)))
    expanded = set()
    while pending:
        origin, formula = pending.pop()
        if not isinstance(formula, str):  # Data tables have no formula text.
            raise ValueError("Cannot verify formula without text")
        for token in Tokenizer(formula).items:
            # A token such as CA2:INDEX( hides one range endpoint. Never
            # infer a range from the function's arguments alone.
            if token.subtype == "OPEN" and ":" in token.value:
                raise ValueError(f"Cannot verify formula range {token.value}")
            if token.subtype in ("OPEN", "RANGE") and re.search(
                r"\b(?:OFFSET|INDIRECT)\(?$", token.value, re.I
            ):
                raise ValueError(f"Cannot verify dynamic formula using {token.value}")
            if token.subtype != "RANGE":
                continue
            tab, _, ref = token.value.lstrip("@").rpartition("!")
            if ":" in tab or "!" in tab or ref.startswith("["):
                raise ValueError(f"Cannot verify formula reference {token.value}")
            tab = tab.strip("'").replace("''", "'").casefold() or origin
            key = ref.casefold()
            definition = names.get((tab, key), names.get((None, key)))
            if definition is not None:
                if (tab, key) not in expanded:
                    expanded.add((tab, key))
                    pending.append((tab, "=" + definition))
                continue
            # A structured reference can use part of a table from any
            # sheet. Bound it by that table, without evaluating selectors.
            table = tables.get(key.partition("[")[0])
            if table:
                ref = table
            elif tab != target:
                continue
            try:
                left, top, right, bottom = range_boundaries(ref)
            except ValueError:
                # Bare identifiers include LET variables. Do not silently
                # discard more complex expressions such as range operators.
                if re.fullmatch(r"[\w.]+", ref):
                    continue
                raise ValueError(f"Cannot verify formula reference {token.value}")
            if ":" not in ref and (left is None or top is None):
                continue  # A local variable such as LET's x is not column X.
            if left is not None and left > right:
                left, right = right, left
            if top is not None and top > bottom:
                top, bottom = bottom, top
            yield left, top, right, bottom


def import_csv_sheets(target, template, imports):
    """Replace the requested sheets as one transaction per workbook group.

    Workbook and CSV paths are nonblank text or text path-like objects.
    The template must exist unless it is the new target itself (parallel
    creation). Imports are a list or tuple of CSV path and sheet name pairs.
    Sheet names must be nonblank Excel titles. Headers and data must not
    produce Excel formulas. Missing CSV fields are written as blanks.

    Replace A1:BZ1000 and the incoming CSV rectangle. Outside both, clear
    numeric cells and retain other cells. Keep standalone merged titles
    right of the CSV. Refuse labelled titles, detected references to these
    titles or numbers, and unresolved references during this check, including
    charts, conditional formatting and function-based range endpoints.
    """
    if not isinstance(imports, (list, tuple)) or not imports:
        raise ValueError("imports must contain CSV path and sheet name pairs")
    for pair in imports:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("each import requires a CSV path and a sheet name")
        _sheet_name((), pair[1])
    for path in (target, template, *(csv for csv, _ in imports)):
        if isinstance(path, os.PathLike):
            path = os.fspath(path)
        if _blank(path) or "\x00" in path:
            raise ValueError(f"Expected a nonblank file path, got {path!r}")
    target, template = Path(target), Path(template)
    existing = template.is_file()
    if not existing and template != target:
        raise FileNotFoundError(f"Template workbook {template!r} not found")
    with _staged_output(target) as staged:
        if existing:
            shutil.copy(template, staged)
        with pd.ExcelWriter(
            staged,
            engine="openpyxl",
            mode="a" if existing else "w",
            if_sheet_exists="overlay" if existing else None,
        ) as writer:
            for csv_path, name in imports:
                data = pd.read_csv(Path(csv_path))
                name = _sheet_name(list(writer.sheets), name)
                width = len(data.columns)
                if name in writer.sheets:
                    sheet = writer.sheets[name]
                    headings = {
                        area.start_cell for area in sheet.merged_cells.ranges
                        if area.min_row == 1 and area.min_col > width
                        and area.start_cell.data_type == "s"
                    }
                    for cell in headings:
                        if (
                            cell.column > width + 1
                            and sheet.cell(1, cell.column - 1).value is not None
                        ):
                            raise ValueError(f"Ambiguous merged text at {name}!{cell.coordinate}")

                    # Inspect only populated cells, even for very sparse templates.
                    # Numbers inside the new CSV will be replaced, not discarded.
                    last_col = column_index_from_string("BZ")
                    outside = {
                        cell for cell in sheet._cells.values()
                        if cell.value is not None and cell.data_type == "n"
                        and (cell.row > 1000 or cell.column > last_col)
                        and (cell.row > len(data) + 1 or cell.column > width)
                    }
                    guarded = headings | outside
                    if guarded:
                        for left, top, right, bottom in _formula_ranges(sheet):
                            for cell in guarded:
                                if (left is None or left <= cell.column <= right) and (
                                    top is None or top <= cell.row <= bottom
                                ):
                                    raise ValueError(f"Formula uses {name}!{cell.coordinate}")

                    for cell in sheet._cells.values():
                        if cell.value is None or cell in headings:
                            continue
                        if cell in outside or (cell.row <= 1000 and cell.column <= last_col):
                            cell.value = None
                data.to_excel(writer, sheet_name=name, index=False)
                # Check what the writer actually stored, including the header,
                # while the workbook is still staged and can be discarded.
                for cell in writer.sheets[name]._cells.values():
                    if (
                        cell.data_type == "f" and cell.row <= len(data) + 1
                        and cell.column <= width
                    ):
                        raise ValueError(f"CSV formula at {name}!{cell.coordinate}")


def copy_reference(files):
    """Copy one saved value. Blank coordinates use the original BH5 to A3 mapping.

    A formula without a saved result (a workbook written by a library, never
    recalculated in Excel) raises ``ValueError`` and leaves the target as it was.
    Excel error values such as ``#N/A`` stay errors in the target.
    """
    source, target = files["source"], files["target"]
    src = Path(source["path"]) / source["workbook"]
    dest = Path(target["path"]) / target["workbook"]
    address = source.get("cell_range") or "BH5"
    values = load_workbook(src, read_only=True, data_only=True)
    formulas = load_workbook(src, read_only=True)
    try:
        sheet = _sheet_name(values.sheetnames, source["worksheet"])
        cell = values[sheet][address]
        value, kind = cell.value, cell.data_type
        if value is None and formulas[sheet][address].data_type == "f":
            raise ValueError(
                f"{src.name}!{sheet}!{address} is a formula without a saved result; "
                "recalculate and save it in Excel first"
            )
    finally:
        values.close()
        formulas.close()

    if dest.exists():
        output = load_workbook(dest)
    else:
        output = Workbook()
        output.active.title = target["worksheet"]
    name = _sheet_name(output.sheetnames, target["worksheet"])
    sheet = output[name] if name in output else output.create_sheet(name)
    cell = sheet[target.get("cell_range") or "A3"]
    cell.value = value
    if kind in ("s", "e"):
        # Text starting with "=" stays text, and #N/A stays an error.
        cell.data_type = kind
    with _staged_output(dest) as staged:
        output.save(staged)
