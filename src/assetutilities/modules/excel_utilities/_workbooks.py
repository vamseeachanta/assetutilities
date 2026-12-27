"""Workbook operations shared by both Excel routers."""

import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from openpyxl import Workbook, load_workbook


@contextmanager
def _staged_output(target):
    """Publish a finished workbook with a single same-filesystem replacement."""
    target = Path(target)
    with TemporaryDirectory(dir=target.parent) as folder:
        staged = Path(folder) / target.name
        yield staged
        staged.replace(target)


def import_csv_sheets(target, template, imports):
    """Replace the requested sheets as one transaction per workbook group."""
    with _staged_output(target) as staged:
        if template:
            shutil.copy(template, staged)
        with pd.ExcelWriter(
            staged,
            engine="openpyxl",
            mode="a" if template else "w",
            if_sheet_exists="overlay" if template else None,
        ) as writer:
            for csv_path, name in imports:
                data = pd.read_csv(csv_path)
                if name in writer.sheets:
                    sheet = writer.sheets[name]
                    # iter_rows would allocate every gap in a sparse template.
                    anchors = {
                        area.start_cell.coordinate for area in sheet.merged_cells.ranges
                    }
                    for cell in sheet._cells.values():
                        # Merged placeholders are read-only and always empty.
                        if cell.value is None:
                            continue
                        if cell.data_type == "s" and cell.coordinate in anchors:
                            continue  # Keep merged text headings.
                        cell.value = None
                data.to_excel(writer, sheet_name=name, index=False)


def copy_reference(files):
    """Copy one saved value. Blank coordinates use the original BH5 to A3 mapping."""
    source, target = files["source"], files["target"]
    src = Path(source["path"]) / source["workbook"]
    dest = Path(target["path"]) / target["workbook"]
    book = load_workbook(src, read_only=True, data_only=True)
    try:
        value = book[source["worksheet"]][source.get("cell_range") or "BH5"].value
    finally:
        book.close()

    if dest.exists():
        output = load_workbook(dest)
    else:
        output = Workbook()
        output.active.title = target["worksheet"]
    name = target["worksheet"]
    sheet = output[name] if name in output else output.create_sheet(name)
    cell = sheet[target.get("cell_range") or "A3"]
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"  # A literal starting with "=" must stay text.
    with _staged_output(dest) as staged:
        output.save(staged)
