from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.shared import Pt
from loguru import logger

from assetutilities.common.path_resolver import PathResolver


class WordUtilities:
    def __init__(self):
        pass

    def router(self, cfg):
        if cfg.task == "search_strings":
            self.search_strings(cfg)
        elif cfg.task == "csv_to_docx":
            self.csv_to_docx(cfg)
        else:
            raise ValueError("Task not found in WorkUtilities")

    def search_strings(self, cfg):
        """Find each text of ``cfg["search_strings"]`` in the paragraphs of a document.

        Stores the paragraphs that hold each text in ``cfg["word_utilities"]``.
        """
        search_strings = cfg.get("search_strings")
        if isinstance(search_strings, str):
            search_strings = [search_strings]
        if not search_strings:
            raise ValueError("search_strings needs at least one text to look for")

        paragraphs = [
            paragraph.text for paragraph in Document(cfg["files"]["file_name"]).paragraphs
        ]
        found = {
            text: [paragraph for paragraph in paragraphs if text in paragraph]
            for text in search_strings
        }
        for text, matches in found.items():
            logger.info(f"'{text}' found in {len(matches)} paragraphs")
        cfg["word_utilities"] = {"search_strings": found}

    def csv_to_docx(self, cfg):
        input_csv = cfg["files"]["file_name"]

        df = pd.read_csv(input_csv, dtype=str, keep_default_na=False)

        # Large integer IDs lose digits if converted through a float.
        for col in df.columns:
            decimals = df[col].str.contains(r"[.eE]")
            if not decimals.any() or df[col].str.match(r"[+-]?0\d").any():
                continue
            numbers = pd.to_numeric(df[col], errors="coerce")
            if (numbers.notna() | df[col].eq("")).all():
                df.loc[decimals, col] = numbers[decimals].round(2).astype(str)

        doc = Document()

        table = doc.add_table(rows=1, cols=len(df.columns))
        table.style = "Table Grid"

        hdr_cells = table.rows[0].cells
        for i, column_name in enumerate(df.columns):
            hdr_cells[i].text = column_name
            for paragraph in hdr_cells[i].paragraphs:
                paragraph.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                for run in paragraph.runs:
                    run.font.size = Pt(10)

        # Row by row as tuples: as a Series, whole numbers next to decimals become 1.0.
        for row in df.itertuples(index=False, name=None):
            row_cells = table.add_row().cells
            for i, cell in enumerate(row):
                row_cells[i].text = str(cell)
                for paragraph in row_cells[i].paragraphs:
                    paragraph.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                    for run in paragraph.runs:
                        run.font.size = Pt(10)

        output_docx = PathResolver.resolve_beside_input(
            input_csv, Path(input_csv).stem + ".docx", cfg
        )
        doc.save(output_docx)

        logger.info(f"CSV file has been converted to {output_docx}")
