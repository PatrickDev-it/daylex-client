"""The text of every kind of file a person receives, said in the reader's language.

`sniff` names a file by its content; `read` gives its text, its sheets or slides, notes on what is missing or
approximate, and the files inside it, which the caller reads again. Word files have their own `docx` reader, for
callers that keep its sections and tables. Hostile files are refused within the limits in `guard`, never by a crash.
PDF and images are the caller's: `read` says so, and `quality.issue` tells whether a PDF page's text layer is usable.
"""

from . import docx, guard, quality
from .formats import MAX_DEPTH, MEDIA_TYPES, convert, mime_of, read, sniff
from .guard import Damaged, Problem, Read, Refused
from .libreoffice import LibreOffice
from .locales import ENGLISH, ITALIAN, KEYS, Locale

__all__ = ["ENGLISH", "ITALIAN", "KEYS", "MAX_DEPTH", "MEDIA_TYPES", "Damaged", "LibreOffice", "Locale", "Problem", "Read",
           "Refused", "convert", "docx", "guard", "mime_of", "quality", "read", "sniff"]
