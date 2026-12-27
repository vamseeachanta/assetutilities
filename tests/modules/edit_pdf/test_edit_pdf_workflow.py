"""Inclusive page ranges have hand-enumerated text and page-count answers."""

from pathlib import Path
import shutil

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


@pytest.mark.parametrize("pages", [[2, 4], [3, 2], [4, 5], [0, 1], [True, 2], [1, 2.5]])
def test_invalid_range_creates_no_output(tmp_path, pages):
    source = tmp_path / "report.pdf"
    _pdf(source, [100, 200, 300])
    with pytest.raises(ValueError, match="page"):
        EditPDF().edit_pdf({"files": [{"io": str(source), "pages": [pages]}]})
    assert list(tmp_path.iterdir()) == [source]
