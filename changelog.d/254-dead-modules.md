### Modules that could not run in a normal install: removed or repaired

- Removed (#254):
  - `common.transform.Transform.get_gis_converted_df_superseded`, which imported `pyproj`, not a dependency;
  - `common/webscraping/loopnet_scraper.py`, which downloaded a page and returned nothing. The `web_scraping` bs4 source `loopnet` now raises `ValueError` naming the removal;
  - `calculation.py`, which printed and returned 10;
  - `modules.pdf_utilities.PDFComments`, which needed `fitz` (PyMuPDF), `pdfannots` and `poppler`, none of them a dependency. No caller was found in digitalmodel, worldenergydata or assetutilities. The name now raises `AttributeError` with the reason;
  - `cli/propagate_to_all.py`, which looked for a module that does not exist and ended the interpreter on import. `assetutils-propagate` provides the same function.
- Repaired, not removed (#254):
  - `common.readers.ReadData.superseded_xlsx_to_df_by_keyword_search` reads .xlsx with `openpyxl`, a dependency, and needs the optional `xlrd` only for legacy .xls, with a message saying so. digitalmodel's VIV fatigue reader calls it;
  - `common.pytest_utilities` imports `pytest` only when a helper needs it, so the module imports without the `test` extra.
- A test imports every module of the package in a fresh interpreter, with and without `pytest` (#254).
