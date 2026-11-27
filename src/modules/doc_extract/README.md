# doc-extract

This Python package turns the files people receive into text, in the reader's language. `sniff` tells what a file
is from its content (a PDF named `.docx` is a PDF); `read` gives its text, one entry per sheet or slide when the
format has them, notes on what was left out or approximated, and the files inside it, which the caller reads again.
A hostile or damaged file never raises: it is a result with a note and `complete=False`.

Install with `python -m pip install .`; the standard library reads everything but two formats, each an extra:
`.[ole]` for Outlook `.msg` (and to tell the old Office files apart by their streams), `.[heic]` for phone photos.
LibreOffice reads the old Office formats, and only when the caller passes a `LibreOffice` converter: without one no
program is started and a note says so. openssl is the second try on a `.p7m`. Both are programs, never imported.

```python
from pathlib import Path
from doc_extract import ENGLISH, ITALIAN, LibreOffice, read, sniff

def text_of(path: Path, depth: int = 0) -> str:
    data = path.read_bytes()
    kind = sniff(path.name, data)
    if kind is None or kind in ("pdf", "image"):
        return ""  # unknown, or the caller's own PDF and OCR pipeline
    found = read(kind, path.name, data, locale=ENGLISH, converter=LibreOffice(timeout_s=60))
    return "\n".join([found.text, *found.notes])  # found.parts: (name, media type, bytes) to read one level deeper
```

| Formats | Read as |
| --- | --- |
| XLSX, ODS, CSV | one unit per sheet, rows as `;`-separated cells; dates, numbers and booleans as the locale writes them |
| PPTX, ODP | one unit per slide, with its speaker notes |
| DOCX (`docx.read`, `docx.tables`), ODT, RTF | flowing text, tables as `|`-joined rows under a table marker |
| HTML, XML, TXT | readable text; an Italian e-invoice (FatturaPA) as an invoice, in its specification's Italian terms |
| EML, M7M, MSG | a header block, the body, and each attachment or forwarded message as a part |
| ZIP, P7M, TSD | each file inside as a part; signatures and time stamps are not verified, and a note says so |
| HEIC | a PNG part for the caller's OCR |
| DOC, XLS, PPT | a PDF part made by LibreOffice, which is also the second try for any Office file that does not parse |
| PDF, images, audio, video, DICOM | recognized; a note says the caller reads them, or that they hold no text |

`MEDIA_TYPES` maps every extension this package recognizes to its media type, for a file picker. `MAX_DEPTH` is
how many container levels a caller should open. `quality.issue(text)` says whether a PDF page's text layer is too
sparse, garbled or fragmented to trust, before OCR.

Every word written for a person comes from a `Locale`: the notes, the headings (`Sheet: ...`), the markers
(`[Table]`), the names given to unnamed parts, the number and date format and the truth values. `ENGLISH` is the
default and `ITALIAN` ships beside it; another language is
`Locale({**ENGLISH.messages, ...}, decimal=",", thousands=".", date="{day}.{month}.{year}", true="WAHR", false="FALSCH")`,
and one that lacks a key, or changes a sentence's `{fields}`, is refused when it is made. A reader that gives up
raises a `Problem` (`Refused` for a hostile file, `Damaged` for a broken one) whose `key` is safe to log and which
`locale.problem(error)` turns into a sentence; `read` does that itself.

The limits that stop a hostile file are constants in `doc_extract.guard`, each with its reason: a ZIP bomb by ratio
or by total size, too many archive entries, XML entities and depth, cells, RTF and MIME nesting, image pixels, text
length. They are read at each call, so a consumer may change one. Nothing is ever written to disk under a name the
file chose; LibreOffice runs with a fresh profile in a fresh directory, a deadline, and none of the caller's
environment but its paths, and on the deadline everything it started is killed.

Run `python -m pytest tests` from this folder. The samples are real files built in code (`doc_extract.samples`);
the tests that need LibreOffice run when `$SOFFICE` names it or it is on the PATH (`$SOFFICE_PROFILE_TEMPLATE` may
name a profile it has started once, to save its first-start work), the HEIC ones when the `heic` extra is installed.
