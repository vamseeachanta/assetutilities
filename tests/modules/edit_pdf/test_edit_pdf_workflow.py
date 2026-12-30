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


def test_embedded_duplicate_outputs_rejected_before_writing(tmp_path):
    files = []
    for folder, width in [("east", 400), ("west", 600)]:
        source = tmp_path / folder / "report.pdf"
        source.parent.mkdir()
        writer = PdfWriter()
        for _ in range(2):
            writer.add_blank_page(width=width, height=800)
        with source.open("wb") as stream:
            writer.write(stream)
        files.append({"io": str(source), "pages": [[1, 2]]})

    results = tmp_path / "results"
    results.mkdir()
    cfg = {"Analysis": {"embed": True, "result_folder": str(results)}, "files": files}
    with pytest.raises(ValueError, match="Duplicate PDF output"):
        EditPDF().edit_pdf(cfg)
    assert not list(results.iterdir())
