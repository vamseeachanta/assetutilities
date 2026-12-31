import os
import re
from contextlib import contextmanager
from html import escape
from itertools import count
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from docx import Document
from loguru import logger

from assetutilities.common._atomic import atomic_open
from assetutilities.common._validation import _blank

from .citations import render_citation


class ReportWriterRegistry:
    """Registry for report writer implementations"""

    _writers = {}

    @classmethod
    def register(cls, writer_name: str, writer_class: type) -> None:
        """Register a writer implementation"""
        if not issubclass(writer_class, ReportWriter):
            raise TypeError(
                f"{writer_class.__name__} must be a subclass of ReportWriter"
            )
        cls._writers[writer_name] = writer_class
        logger.info(f"Registered writer: {writer_name}")

    @classmethod
    def get_writer(cls, writer_name: str) -> Optional[type]:
        """Get a writer implementation by name"""
        return cls._writers.get(writer_name)


class ReportWriter(ABC):
    """Abstract base class for report writers"""

    #: File format the writer produces; None when a custom writer does not say.
    report_format: Optional[str] = None

    def __init__(self, dom: Any):
        """Accept a report DOM with a supported format and output paths.

        Embedded reports require a nonblank text stub when provided and a
        destination inside the run root with no other hard links.
        """
        self.dom = dom
        self.validate_paths()
        self.target_file = self._generate_target_filename()
        root = self.dom.important_paths.get("_embedded_root")
        if root is not None:
            target = (self.output_dir / self.target_file).resolve()
            if not target.is_relative_to(Path(root).resolve()):
                raise ValueError("Report target is outside the embedded root")
            if target.exists() and target.stat().st_nlink > 1:
                raise ValueError("Report target has multiple hard links")

    def validate_paths(self) -> None:
        """Validate and normalize paths from DOM"""
        root = os.path.normpath(self.dom.important_paths["project_root"])
        outputs = self.dom.important_paths["outputs_path"]
        self.output_dir = Path(os.path.join(root, outputs))
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def flush(self) -> None:
        """Write report to file"""
        pass

    @classmethod
    def validate_writer_class(cls, class_name: str) -> bool:
        """
        Validate if the specified writer class exists and is properly implemented
        """
        writer_class = ReportWriterRegistry.get_writer(class_name)
        if writer_class and issubclass(writer_class, ReportWriter):
            return True
        logger.error(f"Writer class {class_name} not found in registry")
        return False

    def _generate_target_filename(self) -> str:
        """Build a filename from the stub, optional timestamp and report type."""
        # Get file stub with default fallback
        file_stub = self.dom.report_details.get("target_file_stub", "default")

        if self.dom.important_paths.get("_embedded_root") is not None and (
            _blank(file_stub) or "\x00" in file_stub
        ):
            raise ValueError("target_file_stub must be nonblank text without NUL")

        # Add timestamp
        timestamp = datetime.now().strftime("%y%m%d-%H%M%S")

        # Get extension from report_details
        extension = self.dom.report_details["target_report_type"].lower()
        if extension not in ["md", "docx", "html"]:
            raise ValueError(f"Unsupported report type: {extension}")

        timestamped = self.dom.report_details.get("timestamped_filename", True)
        if not isinstance(timestamped, bool):
            raise ValueError("timestamped_filename must be a boolean")
        if not timestamped:
            return f"{file_stub}.out.{extension}"
        return f"{file_stub}.{timestamp}.out.{extension}"

    @contextmanager
    def _output(self, binary=False):
        """Replace fixed outputs atomically and create timestamped files exclusively."""
        path = Path(self.output_dir) / self.target_file
        options = {} if binary else {"encoding": "utf-8", "newline": "\n"}
        if not self.dom.report_details.get("timestamped_filename", True):
            with atomic_open(path, "wb" if binary else "w", **options) as stream:
                yield stream
            logger.info(f"Generated report at: {path}")
            return

        target = Path(self.target_file)
        base = target.name.removesuffix(".out" + target.suffix)
        for index in count():
            try:
                stream = path.open("xb" if binary else "x", **options)
                break
            except FileExistsError:
                target = target.with_name(f"{base}.{index + 1}.out{target.suffix}")
                path = Path(self.output_dir) / target
        self.target_file = str(target)
        try:
            with stream:
                yield stream
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        logger.info(f"Generated report at: {path}")


class DefaultMDWriter(ReportWriter):
    """Default implementation of markdown report writer"""

    report_format = "md"

    def __init__(self, dom: Any):
        super().__init__(dom)

    def flush(self) -> None:
        """Generate markdown report"""

        with self._output() as f:
            # Write first section
            f.write(f"# {self.dom.first_section.name}\n")
            for para in self.dom.first_section.paragraphs:
                if para.get("type") == "citation":
                    f.write(render_citation(para, self.dom.references) + "\n")
                else:
                    f.write(f"{para['content']}\n")
            f.write("\n")

            # Write remaining sections
            for section in self.dom.sections:
                f.write(f"## {section.name}\n")

                # Write paragraphs
                for para in section.paragraphs:
                    if para.get("type") == "citation":
                        f.write(render_citation(para, self.dom.references) + "\n")
                    elif para["type"] == "markdown_table":
                        f.write(f"{para['content']}\n")
                    else:  # text type
                        f.write(f"{para['content']}\n")

                # Write subsections if any
                if hasattr(section, "subsections"):
                    for subsection in section.subsections:
                        f.write(f"### {subsection['name']}\n")
                        for para in subsection["paragraphs"]:
                            if para.get("type") == "citation":
                                f.write(
                                    render_citation(para, self.dom.references) + "\n"
                                )
                            elif para["type"] == "markdown_table":
                                f.write(f"{para['content']}\n")
                            else:  # text type
                                f.write(f"{para['content']}\n")


class DefaultDOCXWriter(ReportWriter):
    """Default implementation of Word document report writer"""

    report_format = "docx"

    def __init__(self, dom: Any):
        super().__init__(dom)

    def _parse_markdown_table(
        self, markdown_table: str
    ) -> tuple[list[str], list[list[str]]]:
        """Parse markdown table into headers and data rows"""
        return parse_markdown_table(markdown_table)

    def _add_table_to_doc(self, doc, markdown_table):
        """Add a table to the Word document"""
        headers, data_rows = self._parse_markdown_table(markdown_table)

        table = doc.add_table(rows=len(data_rows) + 1, cols=len(headers))
        table.style = "Table Grid"

        # Add headers
        header_cells = table.rows[0].cells
        for i, header in enumerate(headers):
            header_cells[i].text = header
            header_cells[i].paragraphs[0].runs[0].bold = True

        # Add data rows
        for i, row_data in enumerate(data_rows):
            row_cells = table.rows[i + 1].cells
            for j, cell_data in enumerate(row_data):
                row_cells[j].text = cell_data

    def flush(self) -> None:
        """Generate Word document report"""

        doc = Document()

        # Write first section
        doc.add_heading(self.dom.first_section.name, level=0)
        for para in self.dom.first_section.paragraphs:
            if para.get("type") == "citation":
                doc.add_paragraph(render_citation(para, self.dom.references))
            elif para["type"] == "markdown_table":
                self._add_table_to_doc(doc, para["content"])
            else:
                doc.add_paragraph(para["content"])

        # Write remaining sections
        for section in self.dom.sections:
            doc.add_heading(section.name, level=1)

            # Write paragraphs
            for para in section.paragraphs:
                if para.get("type") == "citation":
                    doc.add_paragraph(render_citation(para, self.dom.references))
                elif para["type"] == "markdown_table":
                    self._add_table_to_doc(doc, para["content"])
                else:
                    doc.add_paragraph(para["content"])

            # Write subsections if any
            if hasattr(section, "subsections"):
                for subsection in section.subsections:
                    doc.add_heading(subsection["name"], level=2)
                    for para in subsection["paragraphs"]:
                        if para.get("type") == "citation":
                            doc.add_paragraph(
                                render_citation(para, self.dom.references)
                            )
                        elif para["type"] == "markdown_table":
                            self._add_table_to_doc(doc, para["content"])
                        else:
                            doc.add_paragraph(para["content"])

        # Save document
        with self._output(binary=True) as stream:
            doc.save(stream)


def parse_markdown_table(markdown_table: str) -> tuple[list[str], list[list[str]]]:
    """Parse the pipe tables used by reportgen, preserving escaped cell pipes."""
    if not isinstance(markdown_table, str):
        raise ValueError("markdown_table content must be text")
    lines = markdown_table.strip().splitlines()

    def cells(line):
        parts = re.split(r"(?<!\\)\|", line.strip())
        if parts[0] == "":
            parts.pop(0)
        if parts and parts[-1] == "":
            parts.pop()
        return [cell.strip().replace(r"\|", "|") for cell in parts]

    if len(lines) < 2:
        raise ValueError("Table requires headers and a separator")
    headers = cells(lines[0])
    separator = cells(lines[1])
    rows = [cells(line) for line in lines[2:] if line.strip()]
    if not headers or any(len(row) != len(headers) for row in [separator, *rows]):
        raise ValueError("Table rows must match the header column count")
    # The second line is discarded, so it must be a separator, not a result row.
    if not all(re.fullmatch(r":?-+:?", cell) for cell in separator):
        raise ValueError("Table second line must be a separator such as |---|---|")
    return headers, rows


class DefaultHTMLWriter(ReportWriter):
    """Self-contained HTML with escaped content and inline print styling."""

    report_format = "html"

    def _paragraph(self, para: dict) -> str:
        if para.get("type") == "citation":
            text = escape(render_citation(para, self.dom.references))
            return f'<p><span class="citation">{text}</span></p>\n'
        if para.get("type") == "markdown_table":
            headers, rows = parse_markdown_table(para["content"])
            head = "".join(f"<th>{escape(cell)}</th>" for cell in headers)
            body = "".join(
                "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
                for row in rows
            )
            return (
                f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>\n"
            )
        return f"<p>{escape(str(para['content']))}</p>\n"

    def flush(self) -> None:
        title = escape(self.dom.first_section.name)
        parts = [
            '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">',
            f"<title>{title}</title>",
            "<style>body{font-family:serif;margin:2em}"
            "table{border-collapse:collapse;margin-block:1em}"
            "th,td{border:thin solid;padding:.4em;text-align:left}"
            "@media print{body{margin:0}h2,h3{break-after:avoid}}</style>",
            f"</head><body><h1>{title}</h1>\n",
        ]
        parts.extend(self._paragraph(p) for p in self.dom.first_section.paragraphs)
        for section in self.dom.sections:
            parts.append(f"<h2>{escape(section.name)}</h2>\n")
            parts.extend(self._paragraph(p) for p in section.paragraphs)
            for subsection in section.subsections:
                parts.append(f"<h3>{escape(subsection['name'])}</h3>\n")
                parts.extend(self._paragraph(p) for p in subsection["paragraphs"])
        parts.append("</body></html>\n")
        with self._output() as stream:
            stream.write("".join(parts))


# Register the writers
ReportWriterRegistry.register("DefaultMDWriter", DefaultMDWriter)
ReportWriterRegistry.register("DefaultDOCXWriter", DefaultDOCXWriter)
ReportWriterRegistry.register("DefaultHTMLWriter", DefaultHTMLWriter)

# - [ ] #todo refactor this
#   - [ ] centralize file path generation and validation (? or want to move to reportgen level probably not.. but just dropping the idea here)
#   - [ ] ensure both classes stick to output file naming conventions followed by SectionMarkdownWriter and SectionDocxWriter classes
#   - [ ] clean up and refactor templates/modules/reportgen/reportgen-cfg.yml removes un-necessary elements like
#         target_md_file, target_word_file.
#         use conventions followed by reportgen-cfg-20in-docx.yml :   target_file_stub, report_writer_class, target_report_type
#   - [ ] pull out _flush_markdown from reportgen.py into a new class here called DefaultMarkdownWriter
#   - [ ] pull out _flush_docx from reportgen.py into a new class here called DefaultDocxWriter
#   - [ ] register these new classes in ReportWriterRegistry
#   - [ ] update reportgen.py to use these new classes
#   - [ ] clean up and refactor reportgen.py to remove the old _flush_markdown and _flush_docx methods
