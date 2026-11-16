# Formula coverage

Coverage here means a comparison against an original cached workbook value. Formula-text interpretation is reported separately and does not establish agreement with an Excel calculation. Numeric comparisons use relative tolerance 1e-9 and absolute tolerance 1e-12, without exceptions; text is compared exactly.

| Workbook | Sheet | Formula cells | Cache-tested | Not cache-tested | Reason |
| --- | --- | ---: | ---: | ---: | --- |
| custom_calculation_polynomial.xlsx | Sheet1 | 12 | 12 | 0 | All cached results compared |
| excel_to_image.xlsx | hidden_metadata | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step01_noc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step01_noc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step01_bc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step01_bc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step01_fc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step01_fc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step01_lc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step01_lc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step02_noc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step02_noc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step02_bc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step02_bc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step02_fc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step02_fc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step02_lc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step02_lc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step03_noc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step03_noc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step03_bc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step03_bc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step03_fc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step03_fc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step03_lc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step03_lc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step07_noc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step07_noc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step07_bc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step07_bc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step07_fc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step07_fc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step07_lc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step07_lc_rpt | 1070 | 0 | 1070 | No cached value |
| excel_to_image.xlsx | bm_step09_noc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step09_bc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step09_lc | 0 | 0 | 0 | No formulas (constants/metadata) |
| excel_to_image.xlsx | bm_step09_fc | 0 | 0 | 0 | No formulas (constants/metadata) |

Totals: custom_calculation_polynomial.xlsx **12 / 12** cached formulas compared; excel_to_image.xlsx **0 / 17,120**. The report workbook has no cached formula values of any type. No cached-value mismatch was encountered. No tolerance was relaxed.

## Additional report verification

All 16 fixture formula sets are equal after replacing the paired raw sheet identifier with RAW. Cell addresses and array-formula ranges are included in the comparison. The normalized formula SHA-256 is `64506bf6cec000cf1c41fa0fbf17b5f9e309212704125433395ad81d80fe3b24`. Each of the 18 table columns also has the same relative formula throughout its 56 rows, checked with openpyxl formula translation.

A restricted independent interpreter evaluates extracted formula text and checks 1,069 formula outputs per report (17,104 total), including the sheet-name helper G2. These are formula-consistency checks, not cached-value comparisons. B4 is excluded from this check because its D2 title identifier is redacted; title assembly is tested with neutral caller metadata instead. The API can calculate B4 when a caller supplies the title prefix.

The 32 report cache tests (16 fixtures and 16 direct-workbook comparisons) explicitly skip because every cache is missing. Separate tests compare each extracted report fixture with a fresh two-pass workbook extraction when the source is present. All direct-workbook tests skip if the source is absent. The polynomial fixture regression remains runnable without the source workbooks.

## Missing-cache record

For every report formula cell, its exact sheet, address and formula are committed in its fixture, and `cached_value` is null. There is no observed cached result against which to report a discrepancy or justify a numeric adjustment. Python outputs can be regenerated with the pure calculation and the fixture adapters in test_bending_report.py. The likely reason is that the source was saved without formula result caches; the file alone cannot establish which application last calculated it.

## Scope and unresolved inputs

Raw sheets and hidden_metadata contain no formulas. Four step09 raw sheets have no paired report, and raw rows 58:60 are outside the report formula references. The chart-helper summary formulas T66:AA68 are implemented and checked against formula text, although their referenced inputs are blank. No formula is excluded because of a macro, an external link, or text concatenation; missing caches and the explicitly redacted title input are the remaining limits.
