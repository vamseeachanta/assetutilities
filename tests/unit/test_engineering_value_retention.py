# ABOUTME: Checks that computed engineering values reach the written output unchanged.
# ABOUTME: Covers report tables in three formats and a command-line workflow run.
"""Value-asserting checks for the common and command-line modules (issue #148).

Inputs are synthetic. The expected values are worked by hand in each test.
"""

import html
import math
import re
import subprocess
import sys

import pandas as pd
import pytest
import yaml
from assetutilities.common.reportgen import reportgen
from assetutilities.common.reportgen.dom import DocumentDOM
from assetutilities.math_helpers import pipe_cross_section_area
from assetutilities.units import TrackedQuantity
from docx import Document


@pytest.fixture
def fresh_report(monkeypatch):
    """The report document is a singleton; keep other tests' sections out."""
    monkeypatch.setattr(DocumentDOM, "_instance", None)


def cells(path):
    """Return the text of every table cell of a written report."""
    if path.suffix == ".docx":
        tables = Document(str(path)).tables
        return [cell.text.strip() for t in tables for row in t.rows for cell in row.cells]
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        return [html.unescape(c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", text)]
    rows = [line for line in text.splitlines() if line.startswith("|")]
    return [cell.strip() for row in rows for cell in row.strip("|").split("|")]


@pytest.mark.parametrize("report_type", ["md", "docx", "html"])
def test_pipe_area_survives_a_written_report(tmp_path, fresh_report, report_type):
    # Outer diameter 0.5 m, wall 0.02 m, so inner diameter 0.46 m:
    # pi/4 * (0.25 - 0.2116) = pi/4 * 0.0384 = 0.0096 * pi m^2.
    area = pipe_cross_section_area(od_m=0.5, wt_m=0.02)
    assert area == pytest.approx(0.0096 * math.pi, rel=1e-12)
    table = f"| Quantity | Value | Unit |\n|---|---|---|\n| Steel area | {area!r} | m^2 |"
    reportgen.run(
        {
            "important_paths": {
                "project_root": str(tmp_path),
                "inputs_path": "inputs",
                "assets_path": "assets",
                "outputs_path": "outputs",
            },
            "report_details": {
                "name": "Synthetic pipe",
                "project_name": "Example",
                "project_num": "0",
                "engineer": "Engineer",
                "reviewer": "Checker",
                "date": "2026-12-18",
                "target_file_stub": "pipe",
                "target_report_type": report_type,
                "timestamped_filename": False,
            },
            "sections_L1": [
                {"name": "Overview", "paragraphs": [["Synthetic example."]]},
                {
                    "name": "Results",
                    "paragraphs": [[{"type": "markdown_table", "content": table}]],
                },
            ],
        }
    )
    (path,) = tmp_path.rglob(f"pipe*.{report_type}")
    written = cells(path)
    position = written.index("Steel area")
    # repr() of a float reads back exactly, so no tolerance is needed.
    assert float(written[position + 1]) == area
    assert written[position + 2] == "m^2"


def test_converted_length_survives_a_command_line_run(tmp_path):
    # One inch is 25.4 mm by definition (NIST SP 811, 2008, Appendix B.8).
    length = TrackedQuantity(1.0, "inch").to("mm").magnitude
    assert length == pytest.approx(25.4, rel=1e-12)
    (tmp_path / "lengths.csv").write_text(f"inch,mm\n1.0,{length!r}\n", encoding="utf-8")
    cfg = {"basename": "csv_utilities", "csv_utilities": {"input_file": "lengths.csv"}}
    (tmp_path / "input.yml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "assetutilities", str(tmp_path / "input.yml")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    written = pd.read_csv(tmp_path / "results" / "lengths_normalized.csv")
    assert written["mm"].tolist() == [length]
    assert written["inch"].tolist() == [1.0]
