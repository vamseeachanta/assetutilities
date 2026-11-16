"""Shared-formula proof, formula-text checks and honest cache coverage."""

import json
from dataclasses import astuple, replace
from pathlib import Path

import pytest
from openpyxl.formula.translate import Translator

from assetutilities.spreadsheet_calcs.bending_report import (
    DynamicsRow, ReportAllowables, ReportMetadata,
    calculate_bending_report, reduce_dynamics_row,
)
from extract_cached_values import extract_workbook
from formula_oracle import FormulaOracle


FIXTURES = Path(__file__).parent / "fixtures"
REPORTS = sorted(FIXTURES.glob("bm*_rpt.json"))
SOURCE = Path(__file__).resolve().parents[1] / "excel_utilities" / "excel_to_image.xlsx"
RELATIVE_TOLERANCE = 1e-9
ABSOLUTE_TOLERANCE = 1e-12


def read_fixture(path):
    return json.loads(path.read_text())


def calculate_fixture(payload):
    sheet = payload["formulas"][0]["sheet"]
    raw_sheet = sheet.removesuffix("_rpt")
    inputs = {(x["sheet"], x["cell"]): x["value"] for x in payload["inputs"]}
    raw_rows = tuple(DynamicsRow(*(
        inputs[raw_sheet, f"{c}{r}"] for c in ("B", "F", *"IJKLMNOPQRSTUVWX")
    )) for r in range(2, 58))
    criteria = ReportAllowables(*(inputs[sheet, c] for c in ("N3", "O3", "P3", "Q3")))
    metadata = ReportMetadata(sheet, inputs[sheet, "F2"])
    report = calculate_bending_report(raw_rows, metadata, criteria)
    actual = {"G2": report.step_label, "B4": report.title}
    for row_number, row in enumerate(report.rows, 9):
        actual.update({f"{c}{row_number}": value for c, value in zip("BCDEFGHIJKLMNOPQRS", astuple(row))})
    for row_number, values in ((66, report.maxima), (67, report.minima), (68, report.allowables)):
        actual.update({f"{c}{row_number}": value for c, value in zip(
            ("H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "AA"), values,
        )})
    assert set(actual) == {item["cell"] for item in payload["formulas"]}
    return actual, raw_rows, metadata


def assert_equal(actual, expected, context):
    if isinstance(expected, (int, float)):
        assert actual == pytest.approx(expected, rel=RELATIVE_TOLERANCE, abs=ABSOLUTE_TOLERANCE), context
    else:
        assert actual == expected, context


def compare_available_caches(payload):
    actual, _, _ = calculate_fixture(payload)
    cached = [x for x in payload["formulas"] if x["cached_value"] is not None]
    if not cached:
        pytest.skip("No cached formula values in report source; formula-text checks are separate")
    for item in cached:
        assert item["cell"] != "B4", "Title needs an unredacted caller input for comparison"
        assert_equal(actual[item["cell"]], item["cached_value"], item)


def test_all_sixteen_normalized_formula_sets_are_identical():
    assert len(REPORTS) == 16
    normalized = []
    for path in REPORTS:
        payload = read_fixture(path)
        assert len(payload["formulas"]) == 1070
        sheet = payload["formulas"][0]["sheet"]
        normalized.append([
            (x["cell"], x["formula"].replace(sheet.removesuffix("_rpt") + "!", "RAW!"), x.get("array_ref"))
            for x in payload["formulas"]
        ])
    assert all(formulas == normalized[0] for formulas in normalized)
    assert len({read_fixture(p)["normalized_formula_sha256"] for p in REPORTS}) == 1


def test_each_table_column_repeats_one_relative_formula():
    formulas = {x["cell"]: x["formula"] for x in read_fixture(REPORTS[0])["formulas"]}
    for column in "BCDEFGHIJKLMNOPQRS":
        origin = f"{column}9"
        for row in range(9, 65):
            address = f"{column}{row}"
            assert Translator(formulas[address], origin=address).translate_formula(origin) == formulas[origin]


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_report_against_independent_formula_text(path):
    payload = read_fixture(path)
    actual, raw_rows, metadata = calculate_fixture(payload)
    oracle = FormulaOracle(payload)
    compared = 0
    for item in payload["formulas"]:
        if item["cell"] == "B4":
            assert actual["B4"] is None  # No identifying title input in public fixtures.
            continue
        expected = oracle.value(item["cell"])
        assert_equal(actual[item["cell"]], expected, item)
        compared += 1
    assert compared == 1069
    # Check title construction independently with explicit neutral caller metadata.
    titled = calculate_bending_report(raw_rows, replace(metadata, title_prefix="neutral"))
    assert titled.title == (
        f"neutral Umbilical Installation - BM installation - {titled.step_label}"
        f" - Dynamic Analysis - {metadata.current_description}"
    )


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_report_fixture_available_caches(path):
    compare_available_caches(read_fixture(path))


@pytest.fixture(scope="module")
def workbook_reports():
    if not SOURCE.is_file():
        pytest.skip("Optional source workbook is absent")
    return extract_workbook(SOURCE)


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_report_fixture_matches_workbook(path, workbook_reports):
    assert read_fixture(path) == workbook_reports[path.stem]


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_report_direct_workbook_available_caches(path, workbook_reports):
    compare_available_caches(workbook_reports[path.stem])


def test_current_direction_and_filename_boundary_behavior():
    _, rows, _ = calculate_fixture(read_fixture(REPORTS[0]))
    raw = replace(rows[0], case_filename="Hs1.25-Tp06.9", reference_current_speed_m_per_s=2,
                  current_factor_dimensionless=0.5, reference_current_direction_deg=180)
    positive = reduce_dynamics_row(raw)
    assert positive.surface_current_speed_m_per_s == 1
    assert positive.current_direction_clockwise_from_north_deg == 270
    assert positive.wave_period_s == 6  # Excel INT floors, it does not round.
    assert positive.wave_height_text_m == "1.25"
    for speed in (0, -2):
        assert reduce_dynamics_row(replace(raw, reference_current_speed_m_per_s=speed)).current_direction_clockwise_from_north_deg == 0
    # The workbook adds one turn once; a modulo implementation would change this.
    assert reduce_dynamics_row(replace(raw, reference_current_direction_deg=810)).current_direction_clockwise_from_north_deg == -360
    assert reduce_dynamics_row(replace(raw, wave_direction_deg=0)).wave_direction_clockwise_from_north_deg == 450
    with pytest.raises(ValueError, match="Missing filename token"):
        reduce_dynamics_row(replace(raw, case_filename="no_tokens"))
