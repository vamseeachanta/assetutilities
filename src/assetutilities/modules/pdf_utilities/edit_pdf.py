import os

import PyPDF2
from loguru import logger

from assetutilities.common.path_resolver import PathResolver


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
        for pages in pages_groups:
            if (
                not isinstance(pages, (list, tuple))
                or len(pages) != 2
                or any(type(n) is not int for n in pages)
                or not 1 <= pages[0] <= pages[1] <= count
            ):
                raise ValueError(f"Invalid page range {pages!r} for {count} pages")

        basename = os.path.basename(file_name)
        suffix = ""
        if cfg.get("Analysis", {}).get("embed"):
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
