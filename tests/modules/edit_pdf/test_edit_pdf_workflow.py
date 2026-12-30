"""Inclusive page ranges have hand-enumerated text and page-count answers."""

import datetime
from pathlib import Path
import shutil

import numpy as np
import pytest
from PyPDF2 import PdfReader, PdfWriter

from assetutilities.modules.pdf_utilities.edit_pdf import EditPDF


def test_split_ranges(tmp_path):
    """[1,2] selects pages 1 and 2; [3,4] selects pages 3 and 4: two each."""
    sample = (
        Path(__file__).resolve().parents[3]
        / "examples/workflows/read_pdf/data/sample.pdf"
    )
    source = tmp_path / "sample.pdf"
    shutil.copyfile(sample, source)
    EditPDF().edit_pdf({"files": [{"io": str(source), "pages": [[1, 2], [3, 4]]}]})
    for start, stop in [(1, 2), (3, 4)]:
        reader = PdfReader(f"{source}_page_{start}-{stop}.pdf")
        assert len(reader.pages) == 2
        assert f"sample page {start}" in reader.pages[0].extract_text()
        assert f"sample page {stop}" in reader.pages[1].extract_text()


def _pdf(path, widths):
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width=width, height=200)
    with path.open("wb") as output:
        writer.write(output)


def test_embedded_same_name_inputs_keep_both_pages(tmp_path):
    files = []
    for case, width in [("caseA", 123), ("caseB", 456)]:
        source = tmp_path / case / "report.pdf"
        source.parent.mkdir()
        _pdf(source, [width])
        files.append({"io": str(source), "pages": [[1, 1]]})
    result = tmp_path / "results"
    result.mkdir()
    EditPDF().edit_pdf(
        {"Analysis": {"embed": True, "result_folder": str(result)}, "files": files}
    )
    assert sorted(
        PdfReader(path).pages[0].mediabox.width for path in result.glob("*.pdf")
    ) == [123, 456]


@pytest.mark.parametrize(
    "pages",
    [
        [2, 4], [3, 2], [4, 5], [0, 1], [True, 2], [1, 2.5], [1.0, 2],
        [float("nan"), 2], [None, 2], ["1", 2], [1 + 0j, 2], [1],
        [np.bool_(True), 2], [np.timedelta64(1, "D"), 2],
        [np.datetime64("2026-01-01"), 2], [datetime.date(2026, 1, 1), 2],
        [datetime.timedelta(days=1), 2], [np.ma.masked, 2],
    ],
)
def test_invalid_range_creates_no_output(tmp_path, pages):
    source = tmp_path / "report.pdf"
    _pdf(source, [100, 200, 300])
    with pytest.raises(ValueError, match="page"):
        EditPDF().edit_pdf({"files": [{"io": str(source), "pages": [pages]}]})
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("analysis", [None, {}])
def test_null_analysis_section_extracts_the_page(tmp_path, analysis):
    source = tmp_path / "report.pdf"
    _pdf(source, [100, 200, 300])
    EditPDF().edit_pdf({"Analysis": analysis, "files": [{"io": str(source), "pages": [[2, 2]]}]})
    reader = PdfReader(f"{source}_page_2-2.pdf")
    assert [page.mediabox.width for page in reader.pages] == [200]


def test_numpy_integer_pages_are_accepted(tmp_path):
    source = tmp_path / "report.pdf"
    _pdf(source, [100, 200, 300])
    EditPDF().edit_pdf({"files": [{"io": str(source), "pages": [[np.int32(1), np.int64(3)]]}]})
    reader = PdfReader(f"{source}_page_1-3.pdf")
    assert [page.mediabox.width for page in reader.pages] == [100, 200, 300]


def test_embedded_duplicate_outputs_rejected_before_writing(tmp_path):
    source = tmp_path / "report.pdf"
    _pdf(source, [400, 600])
    files = [{"io": str(source), "pages": [[1, 2], [np.int32(1), 2]]}]
    results = tmp_path / "results"
    results.mkdir()
    cfg = {"Analysis": {"embed": True, "result_folder": str(results)}, "files": files}
    with pytest.raises(ValueError, match="Duplicate PDF output"):
        EditPDF().edit_pdf(cfg)
    assert not list(results.iterdir())


@pytest.mark.parametrize("invalid", [
    True, np.bool_(False), np.ma.masked, np.nan, 1j, datetime.timedelta(days=1),
    datetime.datetime(2026, 1, 1), np.timedelta64(1, "ns"), np.datetime64("2026-01-01"), "0",
])
def test_invalid_pdf_selection_is_refused(tmp_path, invalid):
    source = tmp_path / "report.pdf"
    _pdf(source, [400])
    cfg = {"files": [{"io": source, "pages": [[1, 1]]}]}
    with pytest.raises(ValueError):
        EditPDF().process_cfg_files(cfg, invalid)
    with pytest.raises(ValueError):
        EditPDF().process_cfg_files(invalid, np.int32(0))
    assert list(tmp_path.iterdir()) == [source]
