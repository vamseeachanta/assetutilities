"""Every module of the package imports, and the parts removed in #254 stay removed."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

import assetutilities

PACKAGE = Path(assetutilities.__file__).parent

# One fresh interpreter imports every .py file, namespace directories included, so a
# module that exits, or needs a package that is not installed, is named (#254).
IMPORT_ALL = r"""
import importlib, json, pathlib, sys, warnings
warnings.simplefilter("ignore")
import assetutilities
root = pathlib.Path(assetutilities.__file__).parent
names = sorted(
    ".".join(("assetutilities",) + p.relative_to(root).with_suffix("").parts).removesuffix(".__init__")
    for p in root.rglob("*.py") if "__pycache__" not in p.parts)
failed = {}
for name in names:
    try:
        importlib.import_module(name)
    except BaseException as exc:  # SystemExit included: an import must not end the process
        failed[name] = f"{type(exc).__name__}: {exc}"
print(json.dumps({"count": len(names), "failed": failed}))
"""


def _import_all(prelude: str = "") -> dict:
    run = subprocess.run([sys.executable, "-c", prelude + IMPORT_ALL], capture_output=True,
                         text=True, timeout=300)
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_every_module_imports():
    result = _import_all()
    assert result["count"] == len([p for p in PACKAGE.rglob("*.py")
                                   if "__pycache__" not in p.parts])
    assert result["failed"] == {}


def test_every_module_imports_without_pytest():
    """pytest belongs to the test extra; no module needs it to import."""
    result = _import_all("import sys; sys.modules['pytest'] = None\n")
    assert result["failed"] == {}


@pytest.mark.parametrize(
    "path",
    [
        "calculation.py",
        "cli/propagate_to_all.py",
        "common/webscraping/loopnet_scraper.py",
        "modules/pdf_utilities/pdf_comments.py",
    ],
)
def test_removed_files_stay_removed(path):
    assert not (PACKAGE / path).exists()


def test_removed_names_are_refused_with_the_reason():
    import assetutilities.modules.pdf_utilities as pdf_utilities
    from assetutilities.common.transform import Transform

    with pytest.raises(AttributeError, match="PDFComments was removed in #254"):
        pdf_utilities.PDFComments
    assert "PDFComments" not in pdf_utilities.__all__
    assert not hasattr(Transform, "get_gis_converted_df_superseded")


def test_keyword_search_reads_xlsx_with_openpyxl(tmp_path):
    """Repaired, not removed: digitalmodel's VIV fatigue reader calls it (#254)."""
    from assetutilities.common.readers.data_reader import ReadData

    book = tmp_path / "life.xlsx"
    rows = [["header", None], ["Fatigue life", None], ["Node", "Life (years)"],
            [1, 120.0], [2, 80.0], [3, 45.0]]
    pd.DataFrame(rows).to_excel(book, sheet_name="Results", header=False, index=False)
    df = ReadData().superseded_xlsx_to_df_by_keyword_search({
        "FileName": str(book), "SheetName": "Results", "KeyWords": ["Fatigue life"],
        "RowsToSkip": 1, "RowsToRead": 3, "Columns": "1st Row"})
    assert list(df["Life (years)"]) == [120.0, 80.0]
    assert list(df["Node"]) == [1, 2]


def test_keyword_search_names_a_missing_keyword_and_a_missing_xlrd(tmp_path, monkeypatch):
    from assetutilities.common.readers.data_reader import ReadData

    book = tmp_path / "life.xlsx"
    pd.DataFrame([["a"], ["b"]]).to_excel(book, sheet_name="S", header=False, index=False)
    with pytest.raises(Exception, match="Error in keyword"):
        ReadData().superseded_xlsx_to_df_by_keyword_search({
            "FileName": str(book), "SheetName": "S", "KeyWords": ["absent"],
            "RowsToSkip": 0, "RowsToRead": 1, "Columns": None})
    monkeypatch.setitem(sys.modules, "xlrd", None)
    with pytest.raises(ImportError, match="legacy .xls workbook needs the optional package xlrd"):
        ReadData().superseded_xlsx_to_df_by_keyword_search({
            "FileName": str(tmp_path / "old.xls"), "SheetName": "S", "KeyWords": ["a"],
            "RowsToSkip": 0, "RowsToRead": 1, "Columns": None})


def test_pytest_utilities_names_the_test_extra_without_pytest():
    code = ("import sys; sys.modules['pytest'] = None\n"
            "from assetutilities.common import pytest_utilities as p\n"
            "p.pytest_deepdiff_nested_dict({'a': 1.0}, {'a': 1.0})\n"
            "try:\n    p.pytest_approx_float_dict({'a': 1.0})\n"
            "except ImportError as e:\n    print(e)\n")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert "install assetutilities[test]" in run.stdout, run.stderr


def test_pytest_utilities_nested_approx_still_compares():
    from assetutilities.common.pytest_utilities import pytest_approx_float_dict

    assert {"a": {"b": 1.0000001}} == pytest_approx_float_dict({"a": {"b": 1.0}}, rel=1e-6)
    assert {"a": {"b": 1.1}} != pytest_approx_float_dict({"a": {"b": 1.0}}, rel=1e-6)
