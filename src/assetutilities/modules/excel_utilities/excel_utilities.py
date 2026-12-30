import datetime
import math
import numbers
import operator
import os
import re
import shutil
from collections.abc import Mapping
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction
import io as io_module
from PIL import Image
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.colors as mcolors
import numpy as np

from loguru import logger
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.utils import get_column_letter, column_index_from_string
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.utils.datetime import WINDOWS_EPOCH, to_excel
from openpyxl.styles.numbers import is_date_format
from openpyxl.styles import PatternFill, Font, Border, Side, Alignment

try:
    import xlwings as xw
    XLWINGS_AVAILABLE = True
except ImportError:
    XLWINGS_AVAILABLE = False

from assetutilities.calculations._checks import require_finite
from assetutilities.common.data import ReadFromExcel
from assetutilities.common.utilities import is_file_valid_func
from assetutilities.devtools._validation import _blank
from ._workbooks import _staged_output, copy_reference, import_csv_sheets

rfe = ReadFromExcel()


# Only evaluate literal SEARCH patterns and literal IF results. Other formulas
# need a cached value from Excel.
_BRANCH = r'(?:"(?:[^"]|"")*"|[+-]?(?:\d+(?:\.\d*)?|\.\d+))'
_SEARCH_IF = re.compile(
    r'IF\(ISNUMBER\(SEARCH\("([^"*?~]+)",\s*(\w+)!(\$?[A-Z]+\$?\d+)\)\),'
    rf'\s*({_BRANCH}),\s*', re.IGNORECASE,
)


def _search_text(value, wb):
    """Text that Excel's SEARCH sees for a cell value, or None if not certain.

    Excel searches text as is, shows logical values as TRUE and FALSE, and
    turns numbers into General text. Dates and times are serial numbers
    (1 January 2026 is 46023 and noon is 0.5), not Python's date text. A
    number that General text could round or write in E notation, and any
    other type, gives None so that no branch is guessed.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, np.bool_)):
        return str(bool(value)).upper()
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time, datetime.timedelta)):
        value = to_excel(value, getattr(wb, "epoch", WINDOWS_EPOCH))
    kind = getattr(getattr(value, "dtype", None), "kind", None)
    if not isinstance(value, numbers.Real) or kind in ("m", "M"):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    if number == int(number) and abs(number) < 1e11:
        return str(int(number))
    text = repr(number)
    digits = text.lstrip("-").replace(".", "").lstrip("0")
    if "e" in text or len(digits) > 15 or abs(number) >= 1e11:
        return None
    return text


_COMPARISONS = {
    "<": operator.lt, "<=": operator.le, "=": operator.eq,
    ">": operator.gt, ">=": operator.ge, "<>": operator.ne,
}
_CONDITION = re.compile(
    r"(<=|>=|<>|[<>=])\s*([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?)"
)


def _display_value(value, number_format):
    """Format a finite real Excel reading using a text number format.

    Accept finite Python and NumPy integers and floats and nonblank Excel
    format strings of up to four sections. Test leading numeric conditions
    before rounding or scaling. Use sign sections only without conditions.
    Keep the reading if conditions do not identify a section reliably.
    Preserve numeric date/time serials and unsupported fractions/exponents.
    General keeps at least two decimal places without losing precision.
    Accounting padding is ignored and a zero is always visible.
    """
    require_finite("value", value)
    if _blank(number_format):
        raise ValueError(f"number_format must be non-empty text, got {number_format!r}")

    # Ignore quoted text, escapes, spacing (_) and fill (*) when looking
    # for placeholders and section breaks, including the Accounting dash.
    literal = r'"[^"]*"|[\\_*].|\[[^\]]*\]'
    sections = re.sub(literal, lambda m: m[0].replace(";", " "), number_format).split(";")
    if len(sections) > 4:
        raise ValueError(f"Invalid number format {number_format!r}")

    number = Decimal(str(value))
    conditions = {}
    for index, section in enumerate(sections):
        for directive in re.findall(literal, section):
            if not directive.startswith("["):
                continue
            test = directive[1:-1].strip()
            if not test.startswith(("<", ">", "=")):
                continue
            match = _CONDITION.fullmatch(test)
            if not match or index in conditions:
                raise ValueError(f"Invalid number format {number_format!r}")
            comparison, threshold = match.groups()
            conditions[index] = _COMPARISONS[comparison](number, Decimal(threshold))
        ops = re.sub(literal, "", section).strip()
        if ops.casefold() in ("general", "@"):
            continue
        # The date detector alone also matches arbitrary words containing m or d.
        if is_date_format(section) and re.fullmatch(
            r"(?:am/pm|a/p|[ymdhs0:.,/ ()-])+@?", ops, re.I
        ):
            continue
        if re.search(r'["\\\[\]_*a-df-z]', ops, re.I):
            raise ValueError(f"Invalid number format {number_format!r}")

    if conditions:
        # Support one or two leading tests and an optional fallback.
        # Text sections and uncertain layouts must never choose precision.
        if list(conditions) not in ([0], [0, 1]):
            return str(value)
        index = next((i for i, matches in conditions.items() if matches), len(conditions))
        if index >= len(sections):
            return str(value)
    else:
        index = 1 if number < 0 else 2 if not number else 0
        if index >= len(sections):
            index = 0
    code = sections[index]
    operators = re.sub(literal, "", code).strip()
    if operators.casefold() in ("general", "@"):
        return f"{number:.2f}" if number.as_tuple().exponent >= -2 else f"{number:f}"
    if is_date_format(code):
        return str(value)
    if "/" in operators:
        mixed = re.fullmatch(r"#\s+(\?+)/(\?+)", operators)
        if not mixed:
            return str(value)
        exact = Fraction(abs(number))
        whole, remainder = divmod(exact.numerator, exact.denominator)
        if not remainder:
            return str(int(number))
        if (
            len(str(remainder)) > len(mixed[1])
            or len(str(exact.denominator)) > len(mixed[2])
        ):
            return str(value)
        sign = "-" if number < 0 else ""
        prefix = f"{whole} " if whole else ""
        return f"{sign}{prefix}{remainder}/{exact.denominator}"

    if re.search(r"[Ee][+-]?[0#?]", operators):
        scientific = re.fullmatch(r"0(?:\.(0+))?([Ee])([+-])(0+)", operators)
        if not scientific:
            return str(value)
        decimals, marker, positive_sign, padding = scientific.groups()
        with localcontext() as context:
            context.rounding = ROUND_HALF_UP
            mantissa, exponent = f"{number:.{len(decimals or '')}E}".split("E")
        # Decimal assigns zero an exponent based on its stored precision.
        power = int(exponent) if number else 0
        sign = "-" if power < 0 else positive_sign.rstrip("-")
        return f"{mantissa}{marker}{sign}{abs(power):0{len(padding)}d}"

    numeric = re.search(r"[0#?,]*\.?[0#?]+|[0#?,]*[0#?]", operators)
    if not numeric:
        return str(value)  # Literal-only section, e.g. a dash for zero.
    whole, _, fraction = numeric[0].partition(".")
    required = len(fraction) - len(fraction.lstrip("0"))
    places = len(fraction)
    if "%" in operators:
        number *= 100
    with localcontext() as context:
        context.rounding = ROUND_HALF_UP
        grouping = "," if re.search(r"[0#?],+[0#?]", whole) else ""
        text = f"{number:{grouping}.{places}f}"
    if places:
        # Optional decimals (# and ?) drop trailing zeros; 0 keeps them.
        integer, decimals = text.split(".")
        decimals = decimals[:required] + decimals[required:].rstrip("0")
        text = f"{integer}.{decimals}"  # Excel keeps the point: 2 under 0.## is "2."
    if "0" not in whole:
        # No mandatory integer digit: 0.49 under #.00 shows .49, as in Excel.
        sign = "-" if text.startswith("-") else ""
        body = text.lstrip("-")
        if body == "0" or body.startswith("0."):
            body = body[1:]
        text = sign + body if body else "0"
    return text + ("%" if "%" in code else "")


class ExcelUtilities:
    def __init__(self) -> None:
        pass

    def router(self, cfg):
        if cfg["task"] == "cross_reference_values_from_closed_workbooks":
            self.cross_reference_values_from_closed_workbooks_xlsxwriter(cfg)
        if cfg["task"] == "custom_calculation":
            self.get_data(cfg)
        return cfg

    def excel_utility_router(self, cfg):
        if cfg["task"] == "cross_reference_values_from_closed_workbooks":
            self.cross_reference_values_from_closed_workbooks_xlsxwriter(cfg)
        if cfg["task"] == "custom_calculation":
            self.get_data(cfg)
        if cfg["task"] == "excel_to_image":
            self.excel_to_image(cfg)
        if cfg["task"] == "csv_copy_to_excel":
            self.csv_copy_to_excel(cfg)
        return cfg

    def cross_reference_values_from_closed_workbooks_xlsxwriter(self, cfg):
        copy_reference(cfg["files"])

    def get_data(self, cfg):
        pass

    def excel_to_image(self, cfg):
        # Default to Excel COM (xlwings) method for best visual quality
        use_xlwings = XLWINGS_AVAILABLE
        use_fallback = cfg.get("use_matplotlib_fallback", False)  # Allow override via config
        
        if not use_fallback:  # Try Excel COM first
            if not XLWINGS_AVAILABLE:
                logger.error("=" * 80)
                logger.error("EXCEL REQUIRED: xlwings library is not installed")
                logger.error("Please install xlwings: pip install xlwings")
                logger.error("Or set 'use_matplotlib_fallback: true' in config to use lower quality fallback")
                logger.error("=" * 80)
                raise ImportError("xlwings is required for high-quality Excel image export")
            
            try:
                # Test if Excel is available
                app = xw.App(visible=False, add_book=False)
                app.quit()
            except Exception as e:
                logger.error("=" * 80)
                logger.error("MICROSOFT EXCEL REQUIRED")
                logger.error("Microsoft Excel is not installed or not accessible on this computer")
                logger.error("Please either:")
                logger.error("  1. Install Microsoft Excel on this computer")
                logger.error("  2. Run this script on a computer with Excel installed")
                logger.error("  3. Set 'use_matplotlib_fallback: true' in config for lower quality output")
                logger.error(f"Technical error: {e}")
                logger.error("=" * 80)
                
                # Check if user wants to fall back
                if not cfg.get("force_excel_only", False):
                    logger.warning("Attempting matplotlib fallback (lower quality)...")
                    use_xlwings = False
                else:
                    raise RuntimeError("Excel is required but not available. Install Excel or change computer.")
        else:
            logger.info("Using matplotlib fallback method as configured")
            use_xlwings = False
        
        for file in cfg["files"]:
            io = file["io"]
            io_basename = os.path.splitext(os.path.basename(io))[0]
            analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
            is_file_valid, io = is_file_valid_func(io, analysis_root_folder)
            
            if not is_file_valid:
                logger.warning(f"File {io} not found, skipping...")
                continue
            
            if use_xlwings:
                self._export_with_xlwings(io, file, io_basename, cfg)
            else:
                self._export_with_openpyxl(io, file, io_basename, cfg)

    def csv_copy_to_excel(self, cfg):
        """Import configured CSV groups using distinct template and output paths.

        Each template must be an existing workbook named by nonblank text
        or a path-like object returning text, relative to the root or absolute.
        Report missing CSVs after processing the other workbook groups.
        """
        missing = []
        groups = cfg["data"]["groups"]
        for group in groups:
            analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
            template_name = group["target"].get("template")
            if isinstance(template_name, os.PathLike):
                template_name = os.fspath(template_name)
            if not isinstance(template_name, str) or not template_name.strip():
                raise ValueError(f"Template workbook must be a file name, got {template_name!r}")
            template_found, template_file = is_file_valid_func(
                template_name, analysis_root_folder
            )
            target_file = group["target"]["filename"]
            is_file_valid = False
            if not cfg["Analysis"].get("embed"):
                is_file_valid, target_file = is_file_valid_func(
                    target_file, analysis_root_folder
                )
            # An embedded run must not pick a file of that name in the current folder.
            if not is_file_valid:
                target_file = os.path.join(analysis_root_folder, target_file)
                os.makedirs(os.path.dirname(target_file), exist_ok=True)
            # A blank or missing template would start an empty workbook and
            # replace the report; the template and the report must also differ.
            if not template_found or not os.path.isfile(template_file):
                raise FileNotFoundError(f"Template workbook {template_name!r} not found")
            if os.path.exists(target_file) and os.path.samefile(template_file, target_file):
                raise shutil.SameFileError(
                    f"Template and target are the same file: {target_file}"
                )
            imports = []
            for csv in group["csvs"]:
                found, path = is_file_valid_func(
                    csv["input"]["filename"], analysis_root_folder
                )
                if not found:
                    missing.append(str(path))
                    break
                imports.append((path, csv["target"]["sheet_name"]))
            else:
                import_csv_sheets(target_file, template_file, imports)
        if missing:
            raise FileNotFoundError(f"CSV not found: {', '.join(missing)}")

    def _export_with_xlwings(self, io, file, io_basename, cfg):
        """Export Excel ranges using xlwings (requires Excel)"""
        app = None
        try:
            app = xw.App(visible=False, add_book=False)
            wb = app.books.open(io)
            
            for sheetname in file["sheet_name"]:
                if sheetname not in [s.name for s in wb.sheets]:
                    logger.warning(f"Sheet {sheetname} not found in {io}, skipping...")
                    continue
                
                ws = wb.sheets[sheetname]
                
                for array_range in file["range"]:
                    start_cell = array_range[0]
                    end_cell = array_range[1]
                    range_str = f"{start_cell}:{end_cell}"
                    
                    output_basename = (
                        io_basename + "_" + sheetname + "_" + 
                        array_range[0] + array_range[1]
                    )
                    
                    for ext in file["output_extension"]:
                        output_filename = output_basename + "." + ext
                        if file["output_dir"] is not None and os.path.isdir(
                            file["output_dir"]
                        ):
                            output_filename = os.path.join(
                                file["output_dir"], output_filename
                            )
                        else:
                            output_filename = os.path.join(
                                cfg["Analysis"]["result_folder"], output_filename
                            )
                        
                        try:
                            # Get the range
                            rng = ws.range(range_str)
                            
                            # Copy as picture and save
                            rng.api.CopyPicture(Format=2)  # 2 = xlBitmap
                            
                            # Create a temporary chart to paste the image
                            chart = ws.charts.add()
                            chart.api.Paste()
                            chart.api.Export(os.path.abspath(output_filename))
                            chart.delete()
                            
                            logger.info(f"Exported {sheetname}!{range_str} to {output_filename}")
                        except Exception as e:
                            logger.error(f"Failed to export range with xlwings: {e}")
            
            wb.close()
        except Exception as e:
            logger.error(f"xlwings export failed: {e}")
        finally:
            if app:
                try:
                    app.quit()
                except Exception as e:
                    logger.debug(f"Excel did not close cleanly: {e}")
    
    def _export_with_openpyxl(self, io, file, io_basename, cfg):
        """Export configured A1 ranges, propagating formatting and write failures.

        Accept a nonblank text workbook path or text path-like object, a
        nonblank text basename and file and analysis configuration mappings.
        Missing sheets and unreadable input workbooks are logged and skipped.
        """
        if isinstance(io, os.PathLike):
            io = os.fspath(io)
        if _blank(io) or "\x00" in io or _blank(io_basename) or "\x00" in io_basename:
            raise ValueError("Expected a workbook path and basename")
        if not isinstance(file, Mapping) or not isinstance(cfg, Mapping):
            raise ValueError("Expected file and analysis configuration mappings")

        try:
            wb_data = load_workbook(io, data_only=True)
            wb_formulas = load_workbook(io, data_only=False)
        except Exception as e:
            logger.error(f"Failed to load workbook {io}: {e}")
            return

        with closing(wb_data), closing(wb_formulas):
            self.wb_data = wb_data
            self.wb_formulas = wb_formulas
            for sheetname in file["sheet_name"]:
                if sheetname not in wb_data.sheetnames:
                    logger.warning(f"Sheet {sheetname} not found in {io}, skipping...")
                    continue

                folder = file["output_dir"]
                if folder is None or not os.path.isdir(folder):
                    folder = cfg["Analysis"]["result_folder"]
                for start, end in file["range"]:
                    for ext in file["output_extension"]:
                        name = f"{io_basename}_{sheetname}_{start}{end}.{ext}"
                        output = os.path.join(folder, name)
                        self._export_range_as_image_openpyxl(
                            wb_data[sheetname], wb_formulas[sheetname],
                            wb_data, wb_formulas, start, end, output,
                        )
                        logger.info(f"Exported {sheetname}!{start}:{end} to {output}")

    def _evaluate_simple_formula(self, formula, wb, depth=0):
        """Evaluate simple Excel formulas for data extraction"""
        # Prevent infinite recursion
        if depth > 10:
            return None  # Return None instead of "[Formula]" so it gets handled properly
            
        if not isinstance(formula, str) or not formula.startswith('='):
            return formula
        
        try:
            # Handle simple cell references like =B9, =r_inputs!B9, =inputs!J2, =strut_dyn!E6
            if '!' in formula and '(' not in formula:
                # Sheet reference like =r_inputs!B9, =inputs!J2, or =strut_dyn!E6
                parts = formula[1:].split('!')
                if len(parts) == 2:
                    sheet_name, cell_ref = parts
                    if sheet_name in wb.sheetnames:
                        ws = wb[sheet_name]
                        try:
                            # First try to get the cell value directly
                            cell = ws[cell_ref]
                            cell_val = cell.value
                            
                            # If it's None and this is strut_dyn sheet, it might have calculated values
                            # Try to look in the data_only workbook if available
                            if cell_val is None and sheet_name == 'strut_dyn':
                                # For strut_dyn sheet, try to get from data_only workbook
                                if hasattr(self, 'wb_data') and sheet_name in self.wb_data.sheetnames:
                                    ws_data = self.wb_data[sheet_name]
                                    cell_data = ws_data[cell_ref]
                                    if cell_data.value is not None:
                                        logger.debug(f"Found strut_dyn value from data_only: {cell_ref} = {cell_data.value}")
                                        return cell_data.value
                                logger.debug(f"strut_dyn reference {cell_ref} returned None, might need calculated value")
                                return None
                            
                            # If it's None, try from the data_only workbook
                            if cell_val is None:
                                # Return None to indicate we couldn't evaluate
                                return None
                            
                            # If it's another formula, recursively evaluate
                            if isinstance(cell_val, str) and cell_val.startswith('='):
                                result = self._evaluate_simple_formula(cell_val, wb, depth + 1)
                                return result
                            else:
                                # It's a direct value, return it
                                return cell_val
                        except Exception as e:
                            logger.debug(f"Error evaluating {formula}: {e}")
                            return None
            elif formula.startswith('=') and '!' not in formula and '(' not in formula:
                # Simple cell reference like =B9, =C10
                # This is a same-sheet reference, return it as-is to be handled later
                return formula
            
            # Each false branch can be another SEARCH-based IF. Validate the
            # entire chain before using a literal, even if the first test hits.
            tests = []
            pos = 1
            while match := _SEARCH_IF.match(formula, pos):
                tests.append(match.groups())
                pos = match.end()
            if not tests or not formula.endswith(")" * len(tests)):
                return ""
            branch = formula[pos:-len(tests)]
            if not re.fullmatch(_BRANCH, branch):
                return ""
            for pattern, sheet, address, yes in tests:
                cell = wb[sheet][address]
                if cell.value is None or cell.data_type in ("f", "e"):
                    return None
                text = _search_text(cell.value, wb)
                if text is None:
                    return None  # Needs a value calculated by Excel.
                if pattern.casefold() in text.casefold():
                    branch = yes
                    break
            if branch.startswith('"'):
                return branch[1:-1].replace('""', '"')
            return float(branch)
        except Exception as e:
            logger.debug(f"Could not evaluate formula {formula}: {e}")
            return ""
    
    def _export_range_as_image_openpyxl(self, worksheet_data, worksheet_formulas, wb_data, wb_formulas, start_cell, end_cell, output_path):
        """Render an A1 range from the paired data and formula sheets to a file.

        Accept openpyxl worksheets with their workbooks, ordered A1 cell
        addresses and a nonblank text or text path-like output filename.
        Blank, logical, text and date/time cells bypass numeric formatting.
        """
        for sheet, book in ((worksheet_data, wb_data), (worksheet_formulas, wb_formulas)):
            if not isinstance(sheet, Worksheet) or not isinstance(book, Workbook) or sheet.parent is not book:
                raise ValueError("Expected an openpyxl worksheet and its workbook")
        if _blank(start_cell) or _blank(end_cell):
            raise ValueError("Expected two A1 cell addresses")
        start_col_letter, start_row = coordinate_from_string(start_cell)
        end_col_letter, end_row = coordinate_from_string(end_cell)
        start_col = column_index_from_string(start_col_letter)
        end_col = column_index_from_string(end_col_letter)
        if start_col > end_col or start_row > end_row:
            raise ValueError("Expected an ordered cell range")

        # Get actual column widths from Excel
        col_widths = []
        for col in range(start_col, end_col + 1):
            col_letter = get_column_letter(col)
            width = worksheet_formulas.column_dimensions[col_letter].width
            if width:
                # Excel width units to approximate character width
                col_widths.append(width)
            else:
                col_widths.append(8.43)  # Excel default width
        
        # Get row heights
        row_heights = []
        for row in range(start_row, end_row + 1):
            height = worksheet_formulas.row_dimensions[row].height
            if height:
                row_heights.append(height)
            else:
                row_heights.append(15)  # Excel default height
        
        # Check for merged cells in the range
        merged_cells = {}
        for merged_range in worksheet_formulas.merged_cells.ranges:
            if (merged_range.min_row >= start_row and merged_range.max_row <= end_row and
                merged_range.min_col >= start_col and merged_range.max_col <= end_col):
                # Store the merged range info
                for row in range(merged_range.min_row, merged_range.max_row + 1):
                    for col in range(merged_range.min_col, merged_range.max_col + 1):
                        if row == merged_range.min_row and col == merged_range.min_col:
                            # This is the top-left cell of the merge
                            merged_cells[(row, col)] = {
                                'rows': merged_range.max_row - merged_range.min_row + 1,
                                'cols': merged_range.max_col - merged_range.min_col + 1,
                                'is_origin': True
                            }
                        else:
                            # This cell is part of a merge but not the origin
                            merged_cells[(row, col)] = {
                                'rows': 0,
                                'cols': 0,
                                'is_origin': False,
                                'origin': (merged_range.min_row, merged_range.min_col)
                            }
        
        # Create lists to hold the data and formatting
        data = []
        cell_colors = []
        text_colors = []
        font_weights = []
        max_col_widths = {}
        
        # Extract data and formatting from the range
        for row in range(start_row, end_row + 1):
            row_data = []
            row_colors = []
            row_text_colors = []
            row_font_weights = []
            
            for col in range(start_col, end_col + 1):
                # Check if this cell is part of a merged range
                merge_info = merged_cells.get((row, col), None)
                
                cell_data = worksheet_data.cell(row=row, column=col)
                cell_formula = worksheet_formulas.cell(row=row, column=col)
                
                # For merged cells, only show content in the origin cell
                if merge_info and not merge_info.get('is_origin', True):
                    # This is part of a merged cell but not the origin - leave it empty
                    value = ""
                else:
                    # Get value - try calculated value first from data_only workbook
                    value = cell_data.value
                    if value is None and cell_formula.value:
                        # If we have a formula but no calculated value, try to evaluate it
                        if isinstance(cell_formula.value, str) and cell_formula.value.startswith('='):
                            # Try to evaluate the formula using both workbooks
                            # First try with data workbook (which might have some calculated values)
                            evaluated = self._evaluate_simple_formula(cell_formula.value, wb_data, 0)
                            if evaluated is None:
                                # If that didn't work, try with formula workbook
                                evaluated = self._evaluate_simple_formula(cell_formula.value, wb_formulas, 0)
                            
                            if evaluated is not None and evaluated != "" and evaluated != cell_formula.value:
                                value = evaluated
                            else:
                                # For simple cell references within the same sheet
                                if cell_formula.value.startswith('=') and '!' not in cell_formula.value:
                                    ref = cell_formula.value[1:].replace('$', '')
                                    try:
                                        ref_cell_data = worksheet_data[ref]
                                        if ref_cell_data.value is not None:
                                            value = ref_cell_data.value
                                        else:
                                            # Try from formula sheet
                                            ref_cell_formula = worksheet_formulas[ref]
                                            if ref_cell_formula.value:
                                                value = self._evaluate_simple_formula(ref_cell_formula.value, wb_data, 0)
                                    except Exception as e:
                                        logger.debug(f"Could not read {ref}: {e}")
                                        value = ""
                                else:
                                    value = ""
                        else:
                            value = cell_formula.value
                
                if value is None:
                    formatted_value = ""
                elif isinstance(value, (bool, np.bool_)):
                    formatted_value = str(bool(value)).upper()
                elif isinstance(value, numbers.Real):
                    formatted_value = _display_value(value, cell_formula.number_format)
                else:
                    formatted_value = str(value)
                row_data.append(formatted_value)
                
                # Get cell background color (use formula sheet for formatting)
                bg_color = '#FFFFFF'  # Default white
                
                # Check if this is a header row (rows 2-3 from the start typically)
                if row - start_row + 1 in [2, 3]:
                    # Apply yellowish/beige background for headers
                    bg_color = '#FFCC99'  # Light orange/beige color similar to reference
                
                if cell_formula.fill and cell_formula.fill.start_color:
                    try:
                        if cell_formula.fill.start_color.rgb:
                            rgb = cell_formula.fill.start_color.rgb
                            if isinstance(rgb, str) and len(rgb) >= 6:
                                # Remove alpha channel if present
                                if len(rgb) == 8:
                                    rgb = rgb[2:]
                                # Check if it's transparent/no fill (00000000 or 000000)
                                if rgb == '000000' or rgb == '00000000':
                                    # Keep the header color if it's a header row
                                    if row - start_row + 1 not in [2, 3]:
                                        bg_color = '#FFFFFF'  # Default to white
                                else:
                                    bg_color = f'#{rgb}'
                        elif cell_formula.fill.start_color.theme is not None:
                            # Handle theme colors 
                            # Keep header color for header rows
                            if row - start_row + 1 not in [2, 3]:
                                bg_color = '#FFFFFF'
                    except (AttributeError, TypeError) as e:
                        logger.debug(f'Cell colour not read: {e}')
                row_colors.append(bg_color)
                
                # Get text color
                text_color = '#000000'  # Default black
                if cell_formula.font and cell_formula.font.color:
                    try:
                        if cell_formula.font.color.rgb:
                            rgb = cell_formula.font.color.rgb
                            if isinstance(rgb, str) and len(rgb) >= 6:
                                if len(rgb) == 8:
                                    rgb = rgb[2:]
                                # Check if it's transparent/default (00000000 or 000000)
                                if rgb == '000000' or rgb == '00000000':
                                    text_color = '#000000'  # Default to black
                                else:
                                    text_color = f'#{rgb}'
                        elif cell_formula.font.color.theme is not None:
                            # Handle theme colors - default to black for now
                            text_color = '#000000'
                    except (AttributeError, TypeError) as e:
                        logger.debug(f'Cell colour not read: {e}')
                row_text_colors.append(text_color)
                
                # Get font weight
                font_weight = 'normal'
                if cell_formula.font and cell_formula.font.bold:
                    font_weight = 'bold'
                row_font_weights.append(font_weight)
                
                # Track maximum width for each column
                col_idx = col - start_col
                if col_idx not in max_col_widths:
                    max_col_widths[col_idx] = 0
                max_col_widths[col_idx] = max(max_col_widths[col_idx], len(formatted_value))
            
            data.append(row_data)
            cell_colors.append(row_colors)
            text_colors.append(row_text_colors)
            font_weights.append(row_font_weights)
        
        # Create figure and axis
        n_rows = end_row - start_row + 1
        n_cols = end_col - start_col + 1
        
        # Calculate figure size based on actual Excel column widths
        # Excel width unit is approximately 1/7 of a character width
        # Convert to inches - using a smaller multiplier for more compact display
        total_width_chars = sum(col_widths)
        fig_width = total_width_chars * 0.12  # Adjusted for better match to reference
        
        # Calculate height based on row heights
        # Excel row height is in points (1/72 inch)
        total_height_points = sum(row_heights)
        fig_height = total_height_points / 72 * 1.3  # Slightly more compact for better match
        
        # Ensure minimum sizes
        fig_width = max(fig_width, 10)
        fig_height = max(fig_height, 5)
        
        fig, ax = plt.subplots(figsize=(fig_width, fig_height))
        ax.axis('tight')
        ax.axis('off')
        
        # Create table with column width ratios based on Excel widths
        col_width_ratios = [w/sum(col_widths) for w in col_widths]
        
        # Create table
        table = ax.table(cellText=data, 
                        cellLoc='center',
                        loc='center',
                        colWidths=col_width_ratios,
                        bbox=[0, 0, 1, 1])
        
        # Style the table
        table.auto_set_font_size(False)
        table.set_fontsize(6)  # Smaller font to match reference and fit more data
        
        # Apply cell-specific styling
        for i in range(n_rows):
            for j in range(n_cols):
                cell = table[(i, j)]
                
                # Set background color
                try:
                    cell.set_facecolor(cell_colors[i][j])
                except ValueError:
                    cell.set_facecolor('#FFFFFF')
                
                # Set text properties
                try:
                    cell.set_text_props(
                        color=text_colors[i][j],
                        weight=font_weights[i][j]
                    )
                except ValueError:
                    cell.set_text_props(color='black')
                
                # Set border
                cell.set_edgecolor('#D0D0D0')
                cell.set_linewidth(0.5)
        
        # Adjust layout and save
        try:
            plt.tight_layout(pad=0.05)
            with _staged_output(output_path) as staged:
                plt.savefig(staged, dpi=200, bbox_inches='tight', pad_inches=0.05)
        finally:
            plt.close(fig)
