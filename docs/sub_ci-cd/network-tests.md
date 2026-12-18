# Offline domain tests and live-data opt-in

The default pytest selection excludes `live_data` and `pdf_integration` tests.
The web-scraping and download domains retain offline coverage while external
service checks require an explicit selection.

## Revision history

| Revision | Date | Change and reason |
|---|---|---|
| Initial | 2026-10-19 | Add offline examples and live-data selection guidance to remove network-dependent quarantine entries. |
| Update | 2026-10-24 | Describe selection without fixed case counts and document timeout and no-op routing coverage. |

## Default and explicit selection

Run the domains without contacting external services:

```sh
uv run pytest tests/modules/web_scraping tests/modules/download_data
```

The offline cases run while the live-data cases are deselected.
The default expression in `pytest.ini` is
`not live_data and not pdf_integration`. Mark new external-service tests with
`@pytest.mark.live_data`; keep offline tests unmarked.

To inspect the live selection without executing it:

```sh
uv run pytest tests/modules/web_scraping tests/modules/download_data --collect-only -m live_data
```

Removing `--collect-only` intentionally executes those live workflows. A command
line `-m` replaces the default expression, including its PDF exclusion; use a
complete expression when selecting another subset. This follows pytest's
[option precedence](https://docs.pytest.org/en/stable/example/simple.html#how-to-change-command-line-options-defaults)
and [marker selection](https://docs.pytest.org/en/stable/example/markers.html).

## Worked offline example

The executable example is
[`test_download_and_process_zip_mocked`](../../tests/modules/download_data/test_zip_offline.py).
Its inputs are an in-memory ZIP containing a directory `well_data/` and the
member `well_data/sample.csv`, with this synthetic content:

```csv
a,b
1,2
```

A fake HTTP response supplies the ZIP for
`https://example.invalid/APDRawData.zip`. The method checks HTTP status, skips
the directory member, reads the CSV, and writes it to pytest's temporary output
directory. The hand-derived filename is the archive stem, an underscore, the
member stem, and `.csv`: `APDRawData_sample.csv`. The answer is exactly that
file, with the same header and data row. These are synthetic test values, with
no physical units or engineering acceptance limits.

```sh
uv run pytest tests/modules/download_data/test_zip_offline.py
```

The companion failure case verifies that an HTTP error propagates without
writing output. Both cases require a timeout and reject unmocked HTTP requests.
The router tests replace both scraper backends and check that only the selected
backend receives the original configuration. The `selenium` and unknown-engine
cases return that configuration without calling either backend.

## Limits

This coverage establishes selection, routing and ZIP conversion behavior. It
does not establish external service availability. The offline tests also run the
packaged and live configurations through the engine, so their shapes are checked.

| Workflow | Status |
|---|---|
| `download_data` | Operational in code: downloads each ZIP file and writes its first 100 rows per member as CSV. The live source was not contacted. |
| `web_scraping`, `scrapy` | Not operational: checks the configuration and warns; no crawl is started. |
| `web_scraping`, `bs4`, source `loopnet` | Calls the listing scraper. The live source was not contacted. |
| `web_scraping`, `bs4`, other sources | Not operational: returns the configuration unchanged. `BS4Scraper` can be called directly. |

The generic quarantine mechanism remains available for unrelated defects; the
network entries associated with
[issue 99](https://github.com/vamseeachanta/assetutilities/issues/99) are removed.
