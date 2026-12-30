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

    @staticmethod
    def _output_path(cfg, file_name, pages):
        return PathResolver.resolve_beside_input(
            file_name,
            f"{os.path.basename(file_name)}_page_{pages[0]}-{pages[1]}.pdf",
            cfg,
        )

    def process_cfg_files(self, cfg, file_index=None):
        # Embedded runs flatten input directories into a single results folder.
        if (cfg.get("Analysis") or {}).get("embed"):
            outputs = set()
            for entry in cfg["files"]:
                for pages in entry["pages"]:
                    output = os.path.normcase(self._output_path(cfg, entry["io"], pages))
                    if output in outputs:
                        raise ValueError(f"Duplicate PDF output: {output}")
                    outputs.add(output)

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

        for pages in pages_groups:
            pdf_writer = PyPDF2.PdfWriter()
            page_range = range(pages[0], pages[1] + 1)

            for page_num, page in enumerate(pdf_reader.pages, 1):
                if page_num in page_range:
                    pdf_writer.add_page(page)

            output = self._output_path(cfg, file_name, pages)
            with open(output, "wb") as out:
                pdf_writer.write(out)

            logger.info(f"Created: {output}")

        # TODO Add results to cfg for tests
