"""pdf-read-aloud: read PDFs aloud in English and Hebrew, skipping footnotes."""
from .extract import analyze, annotate, report

__all__ = ["analyze", "annotate", "report"]
__version__ = "0.1.0"
