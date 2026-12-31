"""
Document Object Model (DOM) for report generation.
"""

from contextvars import Context, ContextVar, copy_context
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

import sympy as im_sympy

from assetutilities.calculations._checks import require_finite

from .standard import _text


def _paragraph_text(value):
    """Keep text verbatim and render finite real scalars without rounding."""
    if isinstance(value, str) or type(value) is int:
        return str(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("paragraph content must be finite")
    else:
        require_finite("paragraph content", value)
    # Validate the scalar, but display its original precision.
    return str(value).removesuffix(".0")


class Section:
    def __init__(self, name: str, title: str = None):
        self.name = name
        self.title = title or name
        self.paragraphs: List[Dict[str, str]] = []  # Changed to match YAML structure
        self.subsections: List[Dict[str, Any]] = []  # Added for L2 sections


class DocumentDOM:
    LATEX_DELIM: str = "$"

    _active = ContextVar("active_report")
    _shared: "DocumentDOM"
    _local_only = ContextVar("local_report_selection_only", default=False)

    @classmethod
    def _writer_context(cls) -> Context:
        """Keep selections made by a writer constructor private until it succeeds."""
        context = copy_context()
        context.run(cls._local_only.set, True)
        return context

    @classmethod
    def current(cls) -> "DocumentDOM":
        """Return the local selection or the shared document without binding it."""
        return cls._active.get(cls._shared)

    def select(self) -> "DocumentDOM":
        """Select this document locally and for workers without a selection."""
        self._active.set(self)
        if not self._local_only.get():
            DocumentDOM._shared = self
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
        """Select this document once its report configuration has loaded."""
        self.load_config(config)
        self.select()

    def load_config(self, config: Dict[str, Any]) -> None:
        """Load a report dictionary without changing the active document."""
        from .citations import parse_references, render_citation

        if not isinstance(config, dict):
            raise ValueError("report config must be a dictionary")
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

    def _process_sections(self, sections_data: List[Dict[str, Any]]) -> None:
        """Load a sequence of section dictionaries without selecting the report."""
        if not isinstance(sections_data, (list, tuple)):
            raise ValueError("sections_L1 must be a list")
        for section_data in sections_data:
            if not isinstance(section_data, dict):
                raise ValueError("each section must be a dictionary")
            section = Section(_text(section_data.get("name"), "section name"))
            section.paragraphs = self._paragraphs(section_data.get("paragraphs", []))
            self._process_subsections(section, section_data.get("sections_L2", []))
            self.sections.append(section)
            self.current_section = section

    def _process_subsections(
        self, section: Section, subsections_data: List[Dict[str, Any]]
    ) -> None:
        """Append a list or tuple of named subsection dictionaries to a Section."""
        if not isinstance(section, Section):
            raise ValueError("subsections require a parent section")
        if not isinstance(subsections_data, (list, tuple)):
            raise ValueError("sections_L2 must be a list")
        for subsection in subsections_data:
            if not isinstance(subsection, dict):
                raise ValueError("each subsection must be a dictionary")
            section.subsections.append(
                {
                    "name": _text(subsection.get("name"), "subsection name"),
                    "paragraphs": self._paragraphs(subsection.get("paragraphs", [])),
                }
            )

    @staticmethod
    def _paragraphs(entries):
        """Read flat or grouped lists/tuples of scalars and typed paragraphs."""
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
                if not isinstance(kind, str) or not kind.isidentifier():
                    raise ValueError("paragraph requires a type identifier")
                # Legacy image, table and expression entries carry their own
                # metadata. Normalize every ordinary paragraph before dispatch.
                if kind != "citation" and (
                    "content" in para
                    or kind in ("text", "number", "markdown_table", "im_sympy")
                ):
                    if "content" not in para:
                        raise ValueError("paragraph requires content")
                    content = para["content"]
                    if kind == "number" and isinstance(content, str):
                        raise ValueError("number paragraph requires a numeric scalar")
                    if kind == "markdown_table" and not isinstance(content, str):
                        raise ValueError("markdown_table paragraph requires text")
                    # YAML loads unquoted calendar dates as date objects.
                    if kind == "text" and type(content) is date:
                        content = content.isoformat()
                    para["content"] = _paragraph_text(content)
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

    def add_paragraph(self, text: Any) -> None:
        """Append UTF-8 text or a finite real scalar without selecting a report."""
        content = _paragraph_text(text)
        content.encode("utf-8")  # Reject malformed text before changing the report.
        if self.current_section is None:
            # A worker using the fallback must stay free to follow the next report.
            self.current_section = Section("default")
            self.sections.append(self.current_section)
        self.current_section.paragraphs.append({"type": "text", "content": content})

    def add_sympy_expression(self, text: str, expr: im_sympy.Expr) -> None:
        """Append a UTF-8 label and a real symbolic expression without selecting."""
        if not isinstance(text, str):
            raise ValueError("expression label requires text")
        # An unconstrained symbol can be real and finite even if SymPy is unsure.
        if (
            not isinstance(expr, im_sympy.Expr)
            or expr.is_real is False
            or expr.is_finite is False
            or expr.has(
                im_sympy.nan, im_sympy.I, im_sympy.oo, -im_sympy.oo, im_sympy.zoo
            )
        ):
            raise ValueError("expected a real, finite SymPy expression")
        latex = im_sympy.latex(expr)
        latex.encode("utf-8")  # Validate both parts before appending the label.
        self.add_paragraph(text)
        self.current_section.paragraphs.append({"type": "im_sympy", "content": latex})


# Calls before the first selection share a document without selecting it.
DocumentDOM._shared = DocumentDOM()
