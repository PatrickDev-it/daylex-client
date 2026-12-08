"""The package as a consumer meets it: its public names, and nothing beyond the standard library loaded with it."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import doc_extract

ROOT = Path(__file__).resolve().parents[1]


def test_the_public_names_are_the_documented_ones():
    assert sorted(doc_extract.__all__) == sorted(
        ["ENGLISH", "ITALIAN", "KEYS", "LIMITS", "MAX_DEPTH", "MEDIA_TYPES", "Damaged", "Engine", "LibreOffice", "Limits",
         "Locale", "OcrPage", "Page", "Pages", "Problem", "Read", "Refused", "convert", "docx", "guard", "identifiers",
         "marks", "mime_of", "pages", "quality", "read", "read_image", "read_pdf", "samples", "sniff"])
    # A name is the package's, or a submodule it names and does not load with itself (samples, for a caller's tests).
    assert all(hasattr(doc_extract, name) or importlib.util.find_spec(f"doc_extract.{name}")
               for name in doc_extract.__all__)
    assert doc_extract.MEDIA_TYPES["docx"].endswith("wordprocessingml.document")


def test_importing_the_package_loads_no_optional_dependency():
    probe = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); import doc_extract; "
             "print(sorted(m for m in ('olefile', 'pillow_heif', 'PIL', 'pypdfium2') if m in sys.modules))")
    done = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"
