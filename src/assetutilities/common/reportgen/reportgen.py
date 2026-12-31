"""
Report generation functionality for Markdown and Word outputs.
"""

from enum import Enum
from typing import Any, Dict

from loguru import logger

from .citations import (
    build_disclosure_section,
    build_provenance_section,
    build_references_section,
)
from .dom import DocumentDOM
from .writers import (
    DefaultDOCXWriter,
    DefaultMDWriter,
    DefaultHTMLWriter,
    ReportWriter,
    ReportWriterRegistry,
)


class ReportFormat(Enum):
    MARKDOWN = "md"
    WORD = "docx"
    HTML = "html"
    PDF = "pdf"


class ReportGenerator:
    def __init__(self):
        """Initialize generator with DOM"""
        self.dom = DocumentDOM()
        self.target_format = ReportFormat.MARKDOWN
        self.writer = None

    def initialize_from_config(self, config: Dict[str, Any]) -> None:
        """Select a report only after its config dictionary and writer succeed.

        Legacy targets are md (also empty text), docx and html, ignoring case.
        An explicit writer must be registered and match the requested format.
        Provenance and timestamp options require Python booleans.
        """
        dom = DocumentDOM()
        dom.load_config(config)
        if dom.references:
            dom.sections.extend(
                [
                    build_references_section(dom.references),
                    build_disclosure_section(),
                ]
            )
        flag = config.get("provenance", bool(dom.references))
        if not isinstance(flag, bool):
            raise ValueError("provenance must be a boolean")
        timestamped = dom.report_details.get("timestamped_filename", True)
        if not isinstance(timestamped, bool):
            raise ValueError("timestamped_filename must be a boolean")
        if flag:
            dom.sections.append(build_provenance_section(config))

        format_type = (
            dom.report_details["target_report_type"] or ReportFormat.MARKDOWN.value
        )
        writer_class = dom.report_details.get("report_writer_class")
        if writer_class is not None and not isinstance(writer_class, str):
            raise ValueError("report_writer_class must be text")
        writer_impl = ReportWriterRegistry.get_writer(writer_class or "")
        writer_format = getattr(writer_impl, "report_format", None)
        if writer_format and writer_format != format_type:
            # Checked before any writer opens the destination (no fallback).
            raise ValueError(
                f"{writer_class} writes {writer_format}, "
                f"not target_report_type {format_type!r}"
            )
        try:
            target_format = ReportFormat(format_type)
        except ValueError as exc:
            raise ValueError(f"Unsupported target_report_type {format_type!r}") from exc
        if target_format == ReportFormat.PDF:
            raise ValueError("PDF output needs reporting_standard: P6")
        dom.report_details["target_report_type"] = target_format.value

        writer = None
        if writer_class:
            paragraphs = [
                paragraph
                for section in [dom.first_section, *dom.sections]
                for paragraph in (
                    section.paragraphs
                    + [p for sub in section.subsections for p in sub["paragraphs"]]
                )
            ]
            if any(p.get("type") == "citation" for p in paragraphs) and (
                writer_impl
                not in (DefaultMDWriter, DefaultDOCXWriter, DefaultHTMLWriter)
            ):
                raise ValueError("citation paragraphs require a default writer")
            if not ReportWriter.validate_writer_class(writer_class):
                raise ValueError(f"Unknown report_writer_class {writer_class!r}")
            # A custom constructor can select a section and then raise.
            writer = DocumentDOM._writer_context().run(writer_impl, dom)

        self.writer = writer
        self.target_format = target_format
        self.dom = dom.select()

    def flush_report(self) -> None:
        """Generate report in target format"""
        # use user specified writer if specified and initialized
        if self.writer:
            logger.info("Using configured report writer")
            self.writer.flush()
            return

        # else Fallback to default writers
        if self.target_format == ReportFormat.MARKDOWN:
            writer = DefaultMDWriter(self.dom)
            writer.flush()
        elif self.target_format == ReportFormat.WORD:
            writer = DefaultDOCXWriter(self.dom)
            writer.flush()
        elif self.target_format == ReportFormat.HTML:
            DefaultHTMLWriter(self.dom).flush()
        elif self.target_format == ReportFormat.PDF:
            self._flush_pdf()

    # Remove _parse_markdown_table and _flush_docx methods as they're now in DefaultDOCXWriter
    def _flush_pdf(self) -> None:
        """Reject unsupported PDF output through the legacy writers."""
        raise NotImplementedError("PDF output needs reporting_standard: P6")


def run(config: Dict[str, Any]) -> None:
    """Entry point called by engine.py"""
    analysis = config.get("Analysis") or {}
    if analysis.get("embed"):
        # An embedded run writes only under its root folder (workspace-hub#3297).
        paths = dict(config.get("important_paths") or {})
        paths.update(
            project_root=analysis["result_folder"],
            outputs_path="",
            _embedded_root=analysis["analysis_root_folder"],
        )
        config = {**config, "important_paths": paths}

    if config.get("reporting_standard") == "P6":
        from .standard import run as run_standard

        return run_standard(config)

    logger.info("Starting report generation...")
    generator = ReportGenerator()
    generator.initialize_from_config(config)
    generator.flush_report()
