import numbers
import os

import PyPDF2
from loguru import logger

from assetutilities.calculations._checks import require_in_range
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
        if file_index is None:
            for file_index in range(0, len(cfg["files"])):
                self.from_pdf_PyPDF2(cfg, file_index)
        else:
            self.from_pdf_PyPDF2(cfg, file_index)

    def from_pdf_PyPDF2(self, cfg, file_index=None):
        file_name = cfg["files"][file_index]["io"]
        pages_groups = cfg["files"][file_index]["pages"]

        file_path = os.path.join(os.getcwd(), file_name)
        pdf_reader = PyPDF2.PdfReader(file_path)

        count = len(pdf_reader.pages)
        pages_groups = [_page_range(pages, count) for pages in pages_groups]

        basename = os.path.basename(file_name)
        suffix = ""
        if (cfg.get("Analysis") or {}).get("embed"):
            # Distinct source directories share the embedded result folder.
            names = [os.path.basename(item["io"]).casefold() for item in cfg["files"]]
            if names.count(basename.casefold()) > 1:
                suffix = f"_{file_index + 1}"

        for start, end in pages_groups:
            pdf_writer = PyPDF2.PdfWriter()
            for index in range(start - 1, end):
                pdf_writer.add_page(pdf_reader.pages[index])

            output = PathResolver.resolve_beside_input(
                file_name,
                f"{basename}_page_{start}-{end}{suffix}.pdf",
                cfg,
            )
            with open(output, "wb") as out:
                pdf_writer.write(out)

            logger.info(f"Created: {output}")

        # TODO Add results to cfg for tests
