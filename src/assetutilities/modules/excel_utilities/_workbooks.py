"""Workbook operations shared by both Excel routers."""

import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.utils import column_index_from_string


@contextmanager
def _staged_output(target):
    """Publish a finished workbook with a single same-filesystem replacement."""
    target = Path(target)
    with TemporaryDirectory(dir=target.parent) as folder:
        staged = Path(folder) / target.name
        yield staged
        staged.replace(target)


def _sheet_name(names, name):
    """Return the existing sheet that Excel would treat as ``name``, else ``name``.

    Excel compares sheet names without regard to case, so ``loads`` is the
    ``Loads`` sheet. Writing a new ``loads1`` beside it would leave the
    referenced readings stale.
    """
    if not isinstance(name, str) or not name:
        raise ValueError(f"sheet name must be non-empty text, got {name!r}")
    matches = [n for n in names if n.casefold() == name.casefold()]
    if len(matches) > 1:
        raise ValueError(f"sheet name {name!r} matches several sheets: {matches}")
    return matches[0] if matches else name


def import_csv_sheets(target, template, imports):
    """Replace the requested sheets as one transaction per workbook group.

    ``target`` is a workbook path and ``imports`` pairs CSV paths with nonempty
    sheet names. Row one keeps merged text headings to the right of the CSV
    and template labels and formulas beyond the original A1:BZ1000 block.
    ``template`` is ``None`` for a new workbook, or the path of an existing
    workbook to start from (the target itself is allowed: it is copied first).
    """
    if template is not None and not Path(template).is_file():
        raise FileNotFoundError(f"Template workbook {template!r} not found")
    with _staged_output(target) as staged:
        if template is not None:
            shutil.copy(template, staged)
        with pd.ExcelWriter(
            staged,
            engine="openpyxl",
            mode="a" if template is not None else "w",
            if_sheet_exists="overlay" if template is not None else None,
        ) as writer:
            for csv_path, name in imports:
                data = pd.read_csv(csv_path)
                name = _sheet_name(list(writer.sheets), name)
                if name in writer.sheets:
                    sheet = writer.sheets[name]
                    # iter_rows would allocate every gap in a sparse template.
                    headings = {
                        area.start_cell.coordinate
                        for area in sheet.merged_cells.ranges
                        if area.min_row == 1 and area.min_col > len(data.columns)
                    }
                    last_header = max(len(data.columns), column_index_from_string("BZ"))
                    for cell in sheet._cells.values():
                        # Merged placeholders are read-only and always empty.
                        if cell.value is None:
                            continue
                        if (
                            cell.row == 1
                            and cell.column > last_header
                            and cell.data_type in ("s", "f")
                        ):
                            continue
                        if cell.data_type == "s" and cell.coordinate in headings:
                            continue
                        cell.value = None
                data.to_excel(writer, sheet_name=name, index=False)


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
