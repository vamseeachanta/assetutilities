"""Read-only extraction of formulas, caches and direct constant dependencies.

Run from the repository root with --output-dir pointing to the fixture directory.
Only the two named source workbooks are supported. No workbook is saved.
"""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional

from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Tokenizer
from openpyxl.utils.cell import get_column_letter, range_boundaries


def formula_text(cell: Any) -> str:
    """Preserve array formula text as well as ordinary formula text."""
    return cell.value if isinstance(cell.value, str) else cell.value.text


def extract_workbook(path: Path) -> Dict[str, Dict[str, Any]]:
    """Read twice; return one fixture per report, or one for the small workbook.

    D2 on reports is a title identifier: deliberately omit its identifying value.
    Every formula and cached value is preserved; missing caches remain JSON null.
    The hidden metadata sheet is represented only by its positional alias.
    """
    if path.name not in {"excel_to_image.xlsx", "custom_calculation_polynomial.xlsx"}:
        raise ValueError("Only the two neutral source workbook names are supported")
    formulas = load_workbook(path, data_only=False)
    cached = load_workbook(path, data_only=True)
    try:
        inventory = []
        formula_sheets = []
        for index, sheet in enumerate(formulas):
            cells = [c for row in sheet for c in row if c.data_type == "f"]
            if cells:
                formula_sheets.append(sheet)
            inventory.append({
                "sheet": sheet.title if not sheet.title.startswith("__$") else "hidden_metadata",
                "sheet_index": index + 1,
                "formula_cells": len(cells),
                "cached_formula_cells": sum(
                    cached[sheet.title][c.coordinate].value is not None for c in cells
                ),
            })
        result = {}
        for sheet in formula_sheets:
            records = []
            dependencies = {}
            normalized = []
            for row in sheet:
                for cell in row:
                    if cell.data_type != "f":
                        continue
                    text = formula_text(cell)
                    record = {
                        "sheet": sheet.title, "cell": cell.coordinate,
                        "formula": text,
                        "cached_value": cached[sheet.title][cell.coordinate].value,
                    }
                    if not isinstance(cell.value, str):
                        record["array_ref"] = cell.value.ref
                    records.append(record)
                    normalized.append((
                        cell.coordinate,
                        text.replace(sheet.title.removesuffix("_rpt") + "!", "RAW!"),
                        record.get("array_ref"),
                    ))
                    for token in Tokenizer(text).items:
                        if token.type != "OPERAND" or token.subtype != "RANGE":
                            continue
                        reference = token.value
                        target = sheet
                        if "!" in reference:
                            target_name, reference = reference.rsplit("!", 1)
                            target = formulas[target_name.strip("'")]
                        left, top, right, bottom = range_boundaries(reference)
                        for r in range(top, bottom + 1):
                            for c in range(left, right + 1):
                                coordinate = f"{get_column_letter(c)}{r}"
                                source = target[coordinate]
                                if source.data_type == "f":
                                    continue
                                item = {
                                    "sheet": target.title, "cell": coordinate,
                                    "value": source.value,
                                }
                                if target.title.endswith("_rpt") and coordinate == "D2":
                                    item["value"] = None
                                    item["redacted"] = "identifying title prefix"
                                dependencies[(target.title, coordinate)] = item
            result[sheet.title] = {
                "source": f"tests/modules/excel_utilities/{path.name}",
                "inventory": inventory,
                "defined_names": list(formulas.defined_names),
                "external_link_count": len(formulas._external_links),
                "normalized_formula_sha256": hashlib.sha256(
                    json.dumps(normalized, separators=(",", ":")).encode()
                ).hexdigest(),
                "formulas": records,
                "inputs": sorted(dependencies.values(), key=lambda x: (x["sheet"], x["cell"])),
            }
        return result
    finally:
        formulas.close()
        cached.close()


def main(argv: Optional[list] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("tests/modules/excel_utilities"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name in ("custom_calculation_polynomial.xlsx", "excel_to_image.xlsx"):
        fixtures = extract_workbook(args.source_dir / name)
        for sheet, payload in fixtures.items():
            stem = "custom_calculation_polynomial" if sheet == "Sheet1" else sheet
            destination = args.output_dir / f"{stem}.json"
            destination.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
            print(f"{destination}: {len(payload['formulas'])} formulas, {len(payload['inputs'])} inputs")


if __name__ == "__main__":
    main()
