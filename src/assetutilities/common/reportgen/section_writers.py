from loguru import logger

from .dom import DocumentDOM
from .writers import DefaultDOCXWriter, ReportWriter, ReportWriterRegistry


class SectionMarkdownWriter(ReportWriter):
    """Write hierarchical Markdown sections."""

    report_format = "md"

    def __init__(self, dom: DocumentDOM):
        if not isinstance(dom, DocumentDOM):
            raise TypeError("SectionMarkdownWriter expects a DocumentDOM instance")
        super().__init__(dom)

        logger.debug(f"Available report details: {self.dom.report_details}")

    def flush(self) -> None:
        """Generate markdown report using target_file, ignoring DOM's target_md_file"""

        with self._output() as f:
            # Write first section
            f.write(f"# {self.dom.first_section.name}\n\n")
            for para in self.dom.first_section.paragraphs:
                f.write(f"{para['content']}\n")
            f.write("\n")

            # Write remaining sections
            for section in self.dom.sections:
                f.write(f"## {section.name}\n\n")

                # Write paragraphs
                for para in section.paragraphs:
                    if para["type"] == "markdown_table":
                        f.write(f"{para['content']}\n\n")
                    else:  # text type
                        f.write(f"{para['content']}\n\n")

                # Write subsections if any
                if hasattr(section, "subsections"):
                    for subsection in section.subsections:
                        f.write(f"### {subsection['name']}\n\n")
                        for para in subsection["paragraphs"]:
                            if para["type"] == "markdown_table":
                                f.write(f"{para['content']}\n\n")
                            else:  # text type
                                f.write(f"{para['content']}\n\n")


class SectionDocxWriter(DefaultDOCXWriter):
    """Write hierarchical Word sections and tables."""

    def __init__(self, dom: DocumentDOM):
        if not isinstance(dom, DocumentDOM):
            raise TypeError("SectionDocxWriter expects a DocumentDOM instance")
        super().__init__(dom)


# Register the writers
ReportWriterRegistry.register("SectionMarkdownWriter", SectionMarkdownWriter)
ReportWriterRegistry.register("SectionDocxWriter", SectionDocxWriter)
