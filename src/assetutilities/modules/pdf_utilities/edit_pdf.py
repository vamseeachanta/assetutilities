import numbers
import os
import sys
from collections import Counter
from collections.abc import Mapping

import PyPDF2
from loguru import logger

from assetutilities.calculations._checks import require_in_range
from assetutilities.common._validation import _blank
from assetutilities.common.path_resolver import PathResolver


def _page_range(pages, count):
    """Return ``(first, last)`` for an inclusive 1-based range of ``count`` pages.

    Accepts a list or tuple of two whole numbers (Python or NumPy integers)
    with 1 <= first <= last <= count. Booleans, NaN, None, floats, dates,
    durations (including NumPy timedelta64), complex values and text are
    refused with ``ValueError`` before any page is written.
    """
    if not isinstance(pages, (list, tuple)) or len(pages) != 2:
        raise ValueError(f"Invalid page range {pages!r} for {count} pages")
    try:
        for number in pages:
            require_in_range("page", number, 1, count)
            if not isinstance(number, numbers.Integral):
                raise ValueError(f"page must be a whole number, got {number!r}")
    except ValueError as error:
        raise ValueError(f"Invalid page range {pages!r} for {count} pages: {error}") from None
    first, last = (int(number) for number in pages)
    if first > last:
        raise ValueError(f"Invalid page range {pages!r} for {count} pages")
    return first, last


class EditPDF:
    def __init__(self) -> None:
        pass

    def edit_pdf(self, cfg, file_index=None):
        parse_library = cfg.get("library", "PyPDF2")
        if parse_library == "PyPDF2":
            self.process_cfg_files(cfg, file_index)
        else:
            raise KeyError("PDF library not programmed")

    def process_cfg_files(self, cfg, file_index=None):
        """Split configured PDFs after checking the final embedded output names.

        Accept a mapping with a list or tuple of file mappings, nonblank text
        paths or text path-like objects and inclusive page pairs. A null or
        omitted Analysis means ordinary output. An embedded run needs a result
        folder. An optional zero-based Python or NumPy integer selects one file.
        """
        if not isinstance(cfg, Mapping) or not isinstance(cfg.get("files"), (list, tuple)):
            raise ValueError("Expected a configuration with a list of PDF files")
        files = cfg["files"]
        if file_index is not None:
            require_in_range("file_index", file_index, 0, len(files) - 1)
            if not isinstance(file_index, numbers.Integral):
                raise ValueError("file_index must be an integer")
            file_index = int(file_index)

        analysis = cfg.get("Analysis")
        if analysis is not None and not isinstance(analysis, Mapping):
            raise ValueError("Analysis must be a mapping or null")
        embed = (analysis or {}).get("embed", False)
        if not isinstance(embed, bool):
            raise ValueError("embed must be a boolean")
        paths = []
        for entry in files:
            if not isinstance(entry, Mapping) or not isinstance(entry.get("pages"), (list, tuple)):
                raise ValueError("Expected a PDF file with a list of page ranges")
            paths.append(entry.get("io"))
        for path in paths + ([analysis.get("result_folder")] if embed else []):
            if isinstance(path, os.PathLike):
                path = os.fspath(path)
            if _blank(path) or "\x00" in path:
                raise ValueError("Expected a nonblank PDF path")

        # Use the full configuration for stable names on single-file reruns.
        names = Counter(os.path.basename(path).casefold() for path in paths)
        outputs = set()
        jobs = []
        for index, path in enumerate(paths):
            if file_index is not None and index != file_index:
                continue
            ranges = []
            basename = os.path.basename(path)
            suffix = f"_{index + 1}" if embed and names[basename.casefold()] > 1 else ""
            for pages in files[index]["pages"]:
                start, end = _page_range(pages, sys.maxsize)
                output = PathResolver.resolve_beside_input(
                    path, f"{basename}_page_{start}-{end}{suffix}.pdf", cfg
                )
                if embed:
                    key = os.path.normcase(output)
                    if key in outputs:
                        raise ValueError(f"Duplicate PDF output: {output}")
                    outputs.add(key)
                ranges.append((start, end, output))
            jobs.append((path, ranges))

        # Open only one input at a time. Check all its bounds before writing.
        for path, ranges in jobs:
            reader = PyPDF2.PdfReader(os.fspath(path))
            count = len(reader.pages)
            for start, end, _ in ranges:
                if end > count:
                    raise ValueError(f"Invalid page range {start}-{end} for {count} pages")
            for start, end, output in ranges:
                pdf_writer = PyPDF2.PdfWriter()
                for index in range(start - 1, end):
                    pdf_writer.add_page(reader.pages[index])
                with open(output, "wb") as out:
                    pdf_writer.write(out)
                logger.info(f"Created: {output}")

    def from_pdf_PyPDF2(self, cfg, file_index=None):
        """Use the same configuration and file selection as process_cfg_files."""
        self.process_cfg_files(cfg, file_index)
