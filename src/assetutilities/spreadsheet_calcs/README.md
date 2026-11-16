# Spreadsheet calculations — sc06

## Workbook map (recorded before implementation)

Sources: `tests/modules/excel_utilities/custom_calculation_polynomial.xlsx` and `tests/modules/excel_utilities/excel_to_image.xlsx`. Workbooks are read only.

| Workbook | Sheet | Formula cells | Cached formula values |
| --- | --- | ---: | ---: |
| custom_calculation_polynomial.xlsx | Sheet1 | 12 | 12 |

custom_calculation_polynomial.xlsx: 1 sheets; 0 defined names; 0 external links.

| excel_to_image.xlsx | hidden_metadata (sheet index 1; vendor title omitted) | 0 | 0 |
| excel_to_image.xlsx | bm_step01_noc | 0 | 0 |
| excel_to_image.xlsx | bm_step01_noc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step01_bc | 0 | 0 |
| excel_to_image.xlsx | bm_step01_bc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step01_fc | 0 | 0 |
| excel_to_image.xlsx | bm_step01_fc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step01_lc | 0 | 0 |
| excel_to_image.xlsx | bm_step01_lc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step02_noc | 0 | 0 |
| excel_to_image.xlsx | bm_step02_noc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step02_bc | 0 | 0 |
| excel_to_image.xlsx | bm_step02_bc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step02_fc | 0 | 0 |
| excel_to_image.xlsx | bm_step02_fc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step02_lc | 0 | 0 |
| excel_to_image.xlsx | bm_step02_lc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step03_noc | 0 | 0 |
| excel_to_image.xlsx | bm_step03_noc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step03_bc | 0 | 0 |
| excel_to_image.xlsx | bm_step03_bc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step03_fc | 0 | 0 |
| excel_to_image.xlsx | bm_step03_fc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step03_lc | 0 | 0 |
| excel_to_image.xlsx | bm_step03_lc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step07_noc | 0 | 0 |
| excel_to_image.xlsx | bm_step07_noc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step07_bc | 0 | 0 |
| excel_to_image.xlsx | bm_step07_bc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step07_fc | 0 | 0 |
| excel_to_image.xlsx | bm_step07_fc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step07_lc | 0 | 0 |
| excel_to_image.xlsx | bm_step07_lc_rpt | 1070 | 0 |
| excel_to_image.xlsx | bm_step09_noc | 0 | 0 |
| excel_to_image.xlsx | bm_step09_bc | 0 | 0 |
| excel_to_image.xlsx | bm_step09_lc | 0 | 0 |
| excel_to_image.xlsx | bm_step09_fc | 0 | 0 |

excel_to_image.xlsx: 37 sheets; 0 defined names; 0 external links.

The polynomial workbook contains labels A6/A12/A18/A24/A30/A36 and extrema G42:L42. Constant inputs are the sparse ranges G7:L41 and blank layback inputs A7/A13/A19/A25/A31/A37. Only I/J/K contain numeric values. There is no polynomial equation, coefficient table, or polynomial evaluation formula in this workbook.

Each report uses raw rows 2:57: B (filename), F (vessel heading), I:L (wave/current data), and M:X (response data). Report results are G2, B4, B9:S64, H66:AA68. Report inputs include F2, D2, and H3:AA3; blank inputs remain explicit. G2 depends on the report sheet name through CELL("filename"). F1 is labelled an override but is unused by formulas. Raw rows 58:60 and the four step09 raw sheets have no report formulas referencing them.

Replacing each paired raw sheet identifier with RAW makes all 1,070 formulas (including array-formula text and location) identical across all 16 report sheets. Numeric and text formula caches are absent throughout the report workbook. No macros or external references are needed by these formulas. No engineering standard or clause is cited in either workbook.

Public-output handling: the hidden metadata sheet title is omitted because it contains a vendor identifier. The report title prefix at D2 is identifying metadata and will be redacted from fixtures. No other unused workbook metadata is exported. The calculation API will accept a caller-supplied title prefix.

## Calculation and units

`polynomial_summary.calculate_layback_summary` reproduces the six layback labels and six range extrema. Inputs are immutable `LaybackSummaryInputs`; lengths are m, angles degrees, and tensions retain the workbook's `Te` notation. Blank range entries are `None`; extrema ignore them and return zero when every entry is blank. Blank layback cells concatenate as empty text. The other response columns are constant workbook data, not polynomial outputs.

`bending_report.calculate_bending_report` accepts a tuple of immutable `DynamicsRow` records, `ReportMetadata`, and optional `ReportAllowables` and `DirectionConvention`. It applies `reduce_dynamics_row` to every row, then calculates maxima/minima and copies allowables. Lengths are m, time s, angles degrees, speed m/s, and loads/tensions kN. The current multiplier is dimensionless. Inputs must already be in these units; any conversion belongs at the caller boundary. No Excel, openpyxl, filesystem access or licensed software is used by these functions.

The row calculation takes Tp and Hs from the first four characters after those filename tokens, exactly as the workbook does. Tp is floored with INT; Hs remains text. Wave direction is `360 - direction + 90`, and relative heading is `wave direction - vessel heading`. Current speed is the product of reference speed and factor; positive current uses `90 - direction`, with 360 added once if negative, and nonpositive current uses direction zero. Connection angle maximum uses `180 - declination minimum`; angle minimum uses `180 - declination maximum`. Other response columns are direct copies. There is no modulo normalization or load conversion in these formulas.

Summary maxima/minima are independent, so they need not describe the same loading condition. H:S are the response columns; T:AA are blank helpers yielding zero extrema and zero direct-reference allowables. Allowables are returned as workbook values, not applied as pass/fail checks. The report title uses an explicit sheet name and optional caller title prefix instead of a file-context side effect. Without the prefix, `title` is `None` and no identifying value is fabricated.

## Standards and clauses

Inspection found no cited engineering standards, clauses or equations in either workbook. The conversion implements the workbook formulas, without importing design rules from an external source.

## Input gaps

- custom_calculation_polynomial.xlsx, Sheet1 A7/A13/A19/A25/A31/A37: layback distances are blank. Keep `None` as the named input value; do not infer distances from adjacent response values.
- Sheet1 G7:H41 and L7:L41: tension, departure-angle and allowable-radius inputs are blank. Keep the blanks and the workbook's zero extrema semantics. The source provides no polynomial coefficients or equation despite its filename.
- Sheet1 G5/I5/J5: tension unit is written `Te`; the force conversion is not defined. The API keeps that notation without assuming a conversion.
- excel_to_image.xlsx, every report N3/O3/Q3: labelled allowable values 11.3 m / 6.9 m / 118 kN have no cited design basis. Preserve them as `ReportAllowables.moonpool_minimum_bend_radius_m`, `layspan_minimum_bend_radius_m`, and `tulip_contact_load_kn` defaults. P3's labelled clearance criterion `>0` is likewise preserved as `moonpool_clearance_criterion_m`.
- Every report C9:C64 and G9:G64 embeds angle literals 360 and 90; L9:M64 embeds 180. No convention reference is given. Preserve named `DirectionConvention` defaults `full_turn_deg`, `north_offset_deg`, `straight_angle_deg`; callers must confirm the intended coordinate convention.
- Every report B9:B64/E9:E64 uses a literal four-character filename field width, kept as `FILENAME_VALUE_CHARACTERS`. G2 truncates the step label to six characters, kept as `REPORT_STEP_CHARACTERS`. No alternative filename specification is supplied.
- Every report S8 says `[kNm]`, but S9:S64 copies raw X2:X57, labelled minimum layspan tension. Keep values in kN as `layspan_tension_min_kn`; resolve the conflicting report label before engineering use.
- Every report D2 is identifying title metadata, redacted from public fixtures under the publication constraint. `ReportMetadata.title_prefix` has no source default and must be supplied by a caller to reproduce B4. This deliberate redaction takes precedence over copying the identifying number into a default.
- Every report G2 uses `CELL("filename")`. The explicit `sheet_name` input supplies its context. Original cached results are absent for all report formulas.

## Fixtures and verification

`tests/modules/spreadsheet_calcs/extract_cached_values.py` reads each source twice with openpyxl (formulas and cached values) without saving it. It emits one polynomial fixture and sixteen report fixtures. Every formula record contains sheet, cell, original formula text, cached value, and array range where applicable. Direct constant dependencies, including blank references, are included: 216 inputs for the polynomial fixture and 1,478 for each report fixture. Report inputs include the 448 blank helper references. D2 has an explicit redaction marker and null value; it is distinguishable from a blank source cell. Unused workbook metadata is not exported.

The report normalized-formula hash is `64506bf6cec000cf1c41fa0fbf17b5f9e309212704125433395ad81d80fe3b24`. Fixture tests compare every available formula cache, using relative tolerance 1e-9 and absolute tolerance 1e-12 for all quantities; text uses exact equality. No looser tolerances are used. All twelve polynomial formulas pass. Report cache comparisons explicitly skip, while an independent restricted formula-text interpreter checks 1,069 outputs per report. This verifies the translation but does not replace an Excel oracle. See [COVERAGE.md](COVERAGE.md) for every sheet and the full limitations.

Run from the job folder (the supplied virtual environment is there):

```bash
PYTHONPATH=repo/src ./.venv/bin/python -m pytest --confcutdir=repo/tests/modules/spreadsheet_calcs -o addopts='' repo/tests/modules/spreadsheet_calcs
```

The collection boundary bypasses an existing parent conftest hook incompatible with the installed pytest; the empty addopts bypasses unrelated repository defaults. Existing tests and configuration are unchanged. To regenerate fixtures from the repository root using the supplied interpreter, run `tests/modules/spreadsheet_calcs/extract_cached_values.py --output-dir tests/modules/spreadsheet_calcs/fixtures`.

## What is left

Obtain an independently approved source copy with calculated report caches, without replacing the original files, then run the existing cache tests against that copy. Confirm the allowable criteria, heading conventions, Te unit meaning, missing polynomial inputs/equation, and the minimum-tension unit label. Reproduce the identifying title only in a caller's private context; it is intentionally absent here. There is no evidence for inventing a polynomial algorithm or step09 reports. This revision is partial in cached-value validation, while providing the shared calculation for every report family member.
