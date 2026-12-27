"""
Document Object Model (DOM) for report generation.
"""

import math
from contextvars import ContextVar
from decimal import Decimal
from typing import Any, Dict, List, Optional

import sympy as im_sympy


def _paragraph_text(value):
    if isinstance(value, str):
        return value
    if (isinstance(value, int) and not isinstance(value, bool)) or (
        isinstance(value, (float, Decimal)) and math.isfinite(value)
    ):
        return str(value).removesuffix(".0")
    raise ValueError("paragraph content must be text or a finite number")


class Section:
    def __init__(self, name: str, title: str = None):
        self.name = name
        self.title = title or name
        self.paragraphs: List[Dict[str, str]] = []  # Changed to match YAML structure
        self.subsections: List[Dict[str, Any]] = []  # Added for L2 sections


class DocumentDOM:
    LATEX_DELIM: str = "$"

    _active = ContextVar("active_report", default=None)

    @classmethod
    def current(cls):
        """Return the report last initialized or selected in this context.

        Constructing a document does not select it, so an unconfigured
        generator cannot divert decorated results from the active report.
        Without an active report, a new document is created and selected.
        """
        document = cls._active.get()
        if document is None:
            document = cls()
            document.select()
        return document

    def select(self) -> "DocumentDOM":
        """Make this document receive decorated calls in this context."""
        self._active.set(self)
        return self

    def __init__(self):
        self.important_paths = {
            "project_root": "",
            "inputs_path": "",
            "outputs_path": "",
            "assets_path": "",
        }
        self.report_details = {
            "name": "",
            "client_logo": "",
            "project_name": "",
            "project_num": "",
            "engineer": "",
            "reviewer": "",
            "date": "",
            "target_file_stub": "",
            "target_report_type": "md",
        }

        # Initialize first section as mandatory
        self.first_section = Section("default")
        self.sections: List[Section] = []
        self.current_section: Optional[Section] = None
        self.references = []

    def _initialize_first_section(self) -> None:
        """Initialize the first section with report details"""
        self.first_section.name = self.report_details["name"]
        table_content = (
            "| | |\n"
            "|:--|--:|\n"
            f"| Project Name | {self.report_details['project_name']} |\n"
            f"| Project # | {self.report_details['project_num']} |\n"
            f"| Engineer | {self.report_details['engineer']} |\n"
            f"| Checker | {self.report_details['reviewer']} |\n"
            f"| Date | {self.report_details['date']} |"
        )
        self.first_section.paragraphs = [
            {"type": "markdown_table", "content": table_content}
        ]

    def initialize_dom_from_config(self, config: Dict[str, Any]) -> None:
        """Initialize DOM from configuration dictionary"""
        from .citations import parse_references, render_citation

        self.references = parse_references(config)
        self.sections = []
        self.current_section = None
        self.report_details = dict(config.get("report_details", {}))
        self.important_paths = config.get("important_paths", {})

        target = config.get(
            "target_report_type", self.report_details.get("target_report_type", "md")
        )
        if not isinstance(target, str):
            raise ValueError("target_report_type must be text")
        self.report_details["target_report_type"] = target.lower()

        # Initialize first section
        self._initialize_first_section()

        # Process all document sections
        if "sections_L1" in config:
            self._process_sections(config["sections_L1"])

        # Validate before a writer creates output, including nested citations.
        for section in [self.first_section, *self.sections]:
            paragraphs = list(section.paragraphs)
            for subsection in section.subsections:
                paragraphs.extend(subsection["paragraphs"])
            for paragraph in paragraphs:
                if paragraph.get("type") == "citation":
                    render_citation(paragraph, self.references)
        self.select()

    def _process_sections(self, sections_data: List[Dict[str, Any]]) -> None:
        """Process all sections from config data"""
        for section_data in sections_data:
            section = self.add_section(section_data["name"])
            section.paragraphs = self._paragraphs(section_data.get("paragraphs", []))
            self._process_subsections(section, section_data.get("sections_L2", []))

    def _process_subsections(
        self, section: Section, subsections_data: List[Dict[str, Any]]
    ) -> None:
        """Process subsections for a section"""
        for subsection in subsections_data or []:
            section.subsections.append(
                {
                    "name": subsection["name"],
                    "paragraphs": self._paragraphs(subsection.get("paragraphs", [])),
                }
            )

    @staticmethod
    def _paragraphs(entries):
        """Accept flat entries and legacy groups without iterating keys or characters."""
        if not isinstance(entries, (list, tuple)):
            raise ValueError("paragraphs must be a list")
        result = []
        for entry in entries:
            group = entry if isinstance(entry, (list, tuple)) else [entry]
            for item in group:
                para = (
                    dict(item)
                    if isinstance(item, dict)
                    else {"type": "text", "content": item}
                )
                kind = para.get("type")
                if not kind:
                    raise ValueError("paragraph requires a type")
                if kind in ("text", "markdown_table", "im_sympy"):
                    if "content" not in para:
                        raise ValueError("paragraph requires content")
                    para["content"] = _paragraph_text(para["content"])
                result.append(para)
        return result

    def add_section(self, name: str, title: str = None) -> Section:
        """Add a new section to the document"""
        self.select()
        section = Section(name, title)
        self.sections.append(section)
        self.current_section = section
        return section

    def switch_to_section(self, name: str) -> Section:
        """Switch to an existing section or create new if not exists"""
        for section in self.sections:
            if section.name == name:
                self.select()
                self.current_section = section
                return section
        return self.add_section(name)

    def add_paragraph(self, text: str) -> None:
        """Add a plain text paragraph to current section"""
        if not self.current_section:
            self.add_section("default")
        self.current_section.paragraphs.append(
            {"type": "text", "content": _paragraph_text(text)}
        )

    """
        Adds a sympy expression as a paragraph to the current section
    """

    def add_sympy_expression(self, text: str, expr: im_sympy.Expr) -> None:
        """Append text and im_sympy expression to current section"""
        if not self.current_section:
            self.add_section("default")
        self.current_section.paragraphs.append({"type": "text", "content": text})
        self.current_section.paragraphs.append(
            {"type": "im_sympy", "content": im_sympy.latex(expr)}
        )


"""

untracked (in git) issues and backlog


"""
