# ABOUTME: Runs both Word tasks through the engine with the YAML files of this folder.
# ABOUTME: Works on copies in a temporary folder, so no tracked file is changed.

import shutil
from pathlib import Path

import pandas as pd
import pytest
from assetutilities.engine import engine
from docx import Document

HERE = Path(__file__).parent


@pytest.fixture
def run(tmp_path, monkeypatch):
    def _run(config, source):
        for name in (config, source):
            shutil.copy(HERE / name, tmp_path)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("sys.argv", ["engine"])
        return engine(config)

    return _run


def test_csv_becomes_a_word_table(run, tmp_path):
    run("word_utilities_df_to_docx.yml", "data/viv_analysis_safety_factors.csv")
    expected = pd.read_csv(tmp_path / "viv_analysis_safety_factors.csv")
    (table,) = Document(tmp_path / "viv_analysis_safety_factors.docx").tables
    rows = [[cell.text for cell in row.cells] for row in table.rows]
    assert rows[0] == list(expected.columns)
    assert len(rows) == len(expected) + 1
    # Whole numbers stay whole, decimals get two places.
    assert rows[1][:4] == ["44.0", "1 yr", "0", "0.7"]
    assert rows[1][-2:] == ["313.53", "627.05"]


def test_texts_are_found_in_a_word_document(run):
    cfg = run("word_utilities_search_string.yml", "search_LNGC.docx")
    found = cfg["word_utilities"]["search_strings"]
    assert found["text that is not there"] == []
    assert len(found["LNG"]) == 2
    assert all("LNG" in paragraph for paragraph in found["LNG"])
