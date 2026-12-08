"""The text of every kind of file a person receives, said in the reader's language.

`sniff` names a file by its content; `read` gives its text, its sheets, slides or pages, notes on what is missing or
approximate, and the files inside it, which the caller reads again. PDFs and photos are read page by page (`pages`):
a PDF's own text, and the pages without a usable one read by the caller's OCR engine. Word files have their own
`docx` reader, for callers that keep its sections and tables. Hostile files are refused within `Limits` the caller
passes (`LIMITS` without them), never by a crash. `samples` builds real files in code for a caller's own tests.

`__all__` is the surface: these names and these submodules, each of which declares its own; nothing else is a
contract.
"""

from . import docx, guard, identifiers, marks, pages, quality
from .formats import MAX_DEPTH, MEDIA_TYPES, convert, mime_of, read, sniff
from .guard import LIMITS, Damaged, Limits, Problem, Read, Refused
from .libreoffice import LibreOffice
from .locales import ENGLISH, ITALIAN, KEYS, Locale
from .pages import Engine, OcrPage, Page, Pages, read_image, read_pdf

__all__ = ["ENGLISH", "ITALIAN", "KEYS", "LIMITS", "MAX_DEPTH", "MEDIA_TYPES", "Damaged", "Engine", "LibreOffice",
           "Limits", "Locale", "OcrPage", "Page", "Pages", "Problem", "Read", "Refused", "convert", "docx", "guard",
           "identifiers", "marks", "mime_of", "pages", "quality", "read", "read_image", "read_pdf", "samples", "sniff"]
