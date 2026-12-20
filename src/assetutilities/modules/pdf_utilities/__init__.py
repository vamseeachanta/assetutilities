# ABOUTME: Package initialization for PDF utilities module
# ABOUTME: Provides PDF reading and editing

# Lazy imports to avoid dependency issues
def __getattr__(name):
    if name == "ReadPDF":
        from assetutilities.modules.pdf_utilities.read_pdf import ReadPDF
        return ReadPDF
    elif name == "EditPDF":
        from assetutilities.modules.pdf_utilities.edit_pdf import EditPDF
        return EditPDF
    elif name == "PDFComments":
        raise AttributeError(
            "PDFComments was removed in #254: it needed fitz (PyMuPDF), pdfannots and "
            "poppler, none of which is a dependency, and no caller was found"
        )
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "ReadPDF",
    "EditPDF",
]
