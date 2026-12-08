# doc-extract

This Python package turns the files people receive into text, in the reader's language. `sniff` tells what a file
is from its content (a PDF named `.docx` is a PDF); `read` gives its text, one entry per sheet or slide when the
format has them, notes on what was left out or approximated, and the files inside it, which the caller reads again.
A hostile or damaged file never raises: it is a result with a note and `complete=False`.

Install with `python -m pip install .`; the standard library reads everything but three formats, each an extra:
`.[ole]` for Outlook `.msg` (and to tell the old Office files apart by their streams), `.[heic]` for phone photos,
`.[pdf]` for PDFs (pypdfium2, and Pillow to render a scanned page). LibreOffice reads the old Office formats, and only
when the caller passes a `LibreOffice` converter: without one no program is started and a note says so. An OCR
engine is the caller's in the same way. openssl is the second try on a `.p7m`. Programs are run, never imported.

```python
from pathlib import Path
from doc_extract import ENGLISH, LibreOffice, read, sniff

def text_of(path: Path, engine=None) -> str:
    data = path.read_bytes()
    kind = sniff(path.name, data)
    if kind is None:
        return ""
    found = read(kind, path.name, data, locale=ENGLISH, converter=LibreOffice(timeout_s=60), ocr=engine)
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
| PDF | one unit per page: its own text, or the caller's OCR engine where that text is missing or unusable |
| PNG, JPEG, TIFF and other images | one page read by the caller's OCR engine; a TIFF of several pages (a fax, an archive scan) one unit per page |
| HEIC | a PNG part for the caller's OCR |
| DOC, XLS, PPT | a PDF part made by LibreOffice, which is also the second try for any Office file that does not parse |
| audio, video, DICOM | recognized; a note says they hold no text |

`MEDIA_TYPES` maps every extension this package recognizes to its media type, for a file picker. `MAX_DEPTH` is
how many container levels a caller should open. `quality.issue(text)` says whether a PDF page's text layer is too
sparse, garbled or fragmented to trust; `read_pdf` sends those pages to OCR.

PDFs and photos are read page by page by `read_pdf` and `read_image`, which give `Pages`: each `Page` with its
number, text, method (`native` or `ocr`), status and the characters found, the pages left for later, and the notes.
A page without a usable text layer is rendered in grayscale at 300 dpi, within `pages.MAX_PIXELS`, and handed to the
engine: any function from PNG bytes to an `OcrPage(text, status, confidence, reason)`, whose status is `read`,
`uncertain` (some words were not read), `empty` or `failed`; any other status stops the reading with a `ValueError`.
Up to `parallel` pages are read at once, in the caller's executor when it passes one. PDFium is not thread-safe, so
it runs under one lock, `pages.PDFIUM`, which a caller that opens PDFs itself must share. `ocr_seconds` bounds the
engine's time: the pages it did not reach are in `Pages.left`, and `ocr_pdf(source, left, engine)` reads them later.
Without an engine a scanned page is `unread` and keeps whatever text layer it had. A damaged or password-protected
PDF is a note, never an exception. The source is bytes or a path, so a file of gigabytes is not loaded whole.
A TIFF of several pages is read the same way by `read_image`, page by page within `max_pages`, `ocr_seconds` and
`max_pixels`; `image_pages(data)` counts its pages from its directories without decoding any, and
`ocr_image(data, left, engine)` reads the pages it left. A page that does not decode fails alone (`image_damaged`).

An engine wraps any reader. With `page-ocr`, a separate package that doc-extract never imports:

```python
from page_ocr import PageReader, ReadError
from doc_extract import OcrPage

def engine(image: bytes) -> OcrPage:
    try:
        page = reader.read(image)  # a PageReader built once, safe from `parallel` threads
    except ReadError:
        return OcrPage(status="failed", reason="no_region_read")
    status = "uncertain" if page.unread else "read" if page.text.strip() else "empty"
    return OcrPage(page.text, status)
```

Every word written for a person comes from a `Locale`: the notes, the headings (`Sheet: ...`), the markers
(`[Table]`), the names given to unnamed parts, the number and date format and the truth values. `ENGLISH` is the
default and `ITALIAN` ships beside it; another language is
`Locale({**ENGLISH.messages, ...}, decimal=",", thousands=".", date="{day}.{month}.{year}", true="WAHR", false="FALSCH")`,
and one that lacks a key, or changes a sentence's `{fields}`, is refused when it is made. A reader that gives up
raises a `Problem` (`Refused` for a hostile file, `Damaged` for a broken one) whose `key` is safe to log and which
`locale.problem(error)` turns into a sentence; `read` does that itself.

The limits that stop a hostile file are a `Limits`, one field each with its reason: a ZIP bomb by ratio or by total
size, too many archive entries, XML entities and depth, cells, RTF and MIME nesting, image pixels, text length.
`LIMITS` holds the defaults. A caller passes its own to `sniff` and `read`
(`limits=dataclasses.replace(LIMITS, max_parts=50)`), and they hold for that call alone, in its thread, so two
consumers in one process never change each other's. `docx` and a `guard.Archive` opened directly keep the limits in
force, which `guard.within(limits)` sets; `docx` opens its archive and parses its parts as every other format does, so
it has the entry, element and depth limits too, and `max_xml_bytes` bounds a standalone XML file as it bounds an
archive's XML part. The byte limits are ordered: a part (`max_part_bytes`, 256 MB) is held whole and often twice, as
bytes and as text, so it stays below what a process can hold twice; an archive's contents (`max_zip_total`) and an XML
part (`max_xml_bytes`) are smaller than it. A DTD is refused as the XML parser reports one, whatever encoding the file
declares, never by searching its bytes: a word inside a comment or a CDATA section is not a DTD, and no encoding
hides one. The name a file chose for itself (an attachment, an archive entry) is shown without its control, format,
line-separator and zero-width characters, in composed form, with its spaces collapsed (`guard.clean_name`): two names
that differed only by what was removed are one, so a caller must not use it as a key. No exception a parser raises on
a damaged or hostile file comes out of `sniff` or `read`: it ends in a note with a closed reason (`unreadable`, or
`damaged` for a parser of structure), and only what the caller's own OCR engine or converter raises reaches the caller.
Nothing is ever written to disk under a name the file chose; LibreOffice runs with a fresh profile in a fresh
directory, a deadline, and none of the caller's environment but its paths, and on the deadline everything it started
is killed. That profile is locked (`libreoffice._SETTINGS`): links are not updated and a link whose referer is not
trusted is not followed, macros are off at the highest level, and the program's own HTTP and HTTPS requests go to a
proxy that is not there. On LibreOffice 26.2 this took a file's remote picture from three requests of its own choosing
to none, in `.odt`, `.docx` and `.doc`, and the conversions still succeeded; a linked file, a DDE field and a
spreadsheet's web functions were never followed by that version, stock or locked. What the lock does not stop is a
program that ignores its own settings, so a deployment that must guarantee it denies the converter its network too.
`LibreOffice(parallel=)` conversions run at once through one instance and two instances share nothing: a process that
wants one limit over all its conversions keeps one instance.

Run `python -m pytest tests` from this folder. The samples are real files built in code (`doc_extract.samples`);
the tests that need LibreOffice run when `$SOFFICE` names it or it is on the PATH (`$SOFFICE_PROFILE_TEMPLATE` may
name a profile it has started once, to save its first-start work), the HEIC ones when the `heic` extra is installed,
the PDF ones when the `pdf` extra is installed.

0.11.0 gives every reader one rule for what a file shows. `Read.complete` means the text is whole: text a reader
saw and could not read (`text_unread`, an RTF stopped short: `rtf_stopped`) or an embedded object makes it false.
`Read.omitted` (last field) names what is not text and was left out on purpose: `image`, `chart`, `media`; it is `()`
for the older formats and for PDF. Text the file hides (Word's hidden runs, hidden rows, columns, sheets and slides)
stands between the hidden marks, with a note. Headers and footers are `[Header]` and `[Footer]`, not
`[word/headerN.xml]`, and one repeated for every page type is written once; a SmartArt diagram reads under
`[Diagram]`. A Strict Open XML file is read as Transitional (`ooxml.transitional`), never as empty and complete. A
spreadsheet formula with no stored value reads `=formula` with a note (`formula_unstored`), and fraction formats read
as fractions. Check boxes read ☐ and ☒; RTF footnotes are read. A mail's date keeps its offset in every format
("(+01:00)", "(UTC)"), and `Locale(zone=)` shows it in one zone instead. A PDF page whose pictures cover
`pages.IMAGE_SHARE` (75%) of it and whose text is under `pages.TEXT_DENSITY` (1 character a square centimetre) goes to
OCR with reason `image_page`; its own text is kept in `Page.layer` and heads the engine's. A FatturaPA shows its
`Divisa` and every amount line (discounts, surcharges, stamp duty, rounding, delivery notes), and notes a total that
does not add up. The locale keys `diagram`, `footer`, `formula_unstored`, `header`, `hidden`, `hidden_cells`,
`hidden_slides`, `hidden_text`, `invoice_delivery`, `invoice_discount`, `invoice_lines`, `invoice_rounding`,
`invoice_stamp`, `invoice_surcharge`, `invoice_total_mismatch`, `rtf_stopped`, `slide_hidden` and `text_unread` are
new, which a `Locale` made for 0.10.0 needs. `rtf.text` and the `office` readers (`office.Doc`) give a fourth value,
the omitted kinds; `markup.html_text(source, loc)` takes the locale and `markup.html_read` gives `Html(text, hidden,
images)`. `samples` gains `repack` and `strict`, `PAGE_BOX`, `pdf(images=, framed=)`, `pptx(hidden=, footer=)` and
`odf(master=)`. The round-trip tests write a file through LibreOffice and read it back.

0.10.0 holds a hostile or broken file to the same limits whatever its format. `docx.read` and `docx.tables` open the
archive with `guard.Archive` and parse each part with the bounded XML path, so a Word file has the entry, element and
depth limits of every other format (a body nested past `max_xml_depth`, 128, is refused: `xml_too_deep`). A
standalone XML file is held to `max_xml_bytes`, and `max_part_bytes` is 256 MB, not 2 GB, since a part is held whole
and often twice. A DTD is refused as expat reports it, in any declared encoding; one inside a comment or a CDATA
section is no longer taken for one. No exception a parser raises on a file comes out of `sniff` or `read`: it ends in
a note (`unreadable`, or `damaged` for a foreign parser); only the caller's own engine and converter raise, and a
seeded fuzz test over every sample holds this. `guard.clean_name` also removes format characters (the right-to-left
override, zero-width ones, the soft hyphen, ZWNJ and ZWJ), separators and C1 controls, composes (NFC) and collapses
spaces. `guard.clip` cuts at a line end only past half its limit, else at a space. A mail reads its HTML part when the
plain one is a stub. A `.msg` attachment of method 6 is reported as an OLE object (`msg_ole_object`). A csv error
that is not a long cell says `csv_malformed`. The locale keys `unreadable`, `csv_malformed` and `msg_ole_object` are
new, which a `Locale` made for 0.9.0 needs. LibreOffice's profile is locked (no link updated or followed, macros off,
HTTP and HTTPS to a proxy that is not there): on LibreOffice 26.2 a file's remote picture no longer makes a request.
`LibreOffice` takes `parallel`, and its slots are the instance's own. `samples.msg(ole=)` is new.

0.9.0 declares its surface: the package's `__all__` names its public names and submodules, now with `marks` and
`samples`, and `samples` declares its own. A consumer that imported anything else was reaching into the package.

0.8.0 names more of what an engine reads wrong in a shape no document writes, so `verified` makes the page
`uncertain`. Within an IBAN, `i` and `o` are look-alikes of 1 and 0 where a digit stands, as `l` was, and the check
decides. An Italian IBAN's body with its country and check digits lost (a stamp over them) is named. So is a codice
fiscale one character short or over, compared with its shape to the letter, since no check is left to make. `DATE`,
added to `ITALIAN`, names a date with a day or a month no calendar has or a year of three digits ("130/3/2025",
"06/07/202"). `GROUPED_FIGURE` also names a figure grouped by commas that ends in one or two digits ("513,532,59").
On a court-file bench, these were wrong values read silently.
0.7.0 says the notes on scanned pages from the pages as they stand, in one place: `pages.ocr_notes(pages, locale)`
gives those still unread, failed or found without text, and `read_pdf`, `read_image`, `ocr_pdf` and `ocr_image`
all take their notes from it, so `ocr_pdf` and `ocr_image` now also name the pages of theirs that failed or came back
blank. A caller that reads the pages left into the pages it keeps calls it on them, and takes away the notes said
before with `Locale.said(key, text)`, true when `text` is that sentence with any values in its fields, digits where
the field is a count, so a note naming a file inside another ("fax.tiff: 2 pages...") is not taken for it. Before
it, a court file read on in the background kept the counts of its first minutes.
0.6.0 reads every page of a TIFF: before it a fax or archive scan of several pages was read as its first page,
with no note for the rest. `read_image` takes `ocr_seconds`, `max_pages`, `max_pixels`, `executor` and `parallel` as
`read_pdf` does, `ocr_image` and `image_pages` are new, and the locale keys `image_pages_unread` (without Pillow, the
pages not read) and `image_damaged` are added, which a `Locale` made for 0.5.0 needs.
0.5.0 adds `LEGAL_REFERENCE` to `ITALIAN`: in an engine's text, an act abbreviation before its number and year, an
article suffix or a code written dotted after the article that is one character off a known one ("D.Lys. n.
231/2002", "art. 2271-his", "art. 615 c.p.e.") makes the page `uncertain`, and is never put back. Letters are
compared, not dots ("DLgs." is D.Lgs.), and the other abbreviations acts go by ("Dir.", "D.P.G.R.") are known as
written. On the 140-file synthetic set it named both misread references and no reference read right.
0.4.0 reads a figure as the file shows it, to the character. A footnote mark or exponent, set raised in a PDF, Word,
RTF or OpenDocument text, is written in superscript digits (`marks.superscript`): 42.956,56 with its note 1 reads
42.956,56¹, never 42.956,561. A PDF page whose text is drawn invisible (a scanner's own reading under the picture)
goes to the engine with the reason `invisible_text`. Word list numbers (1., a), Art. 3, II.2) are written before their
paragraph, as Word counts them from the numbering and the styles, and so are an OpenDocument text's list and heading
numbers from its list and outline styles; a passage moved with revisions reads once, where it
went; a drawing's fallback copy is left out; a non-breaking hyphen is kept. A spreadsheet amount is rounded as Excel
shows it, from its 15 significant digits with a half away from zero: 0.125 at two places is 0.13, never 0.12. An
e-invoice quantity or rate keeps every decimal it has: 2.125 reads 2,125, never 2,12.
`identifiers` checks the IBANs, codici fiscali and partite IVA of an engine's text (`verify(text)`, or
`verified(page)` around an engine): a character the identifier's shape forbids where it stands (0 where an Italian
IBAN has its CIN letter) is put back as its look-alike when the check then holds, and an identifier whose check fails
makes the page `uncertain` with the reason `unverified_identifier`. A check digit is never guessed. So does a figure
grouped by thousands that ends in a group of one or two digits (`GROUPED_FIGURE`: "8.438.20", a decimal comma read as
a dot or a digit lost), which is never put back.
0.3.0 takes the limits from the caller (`Limits`, `LIMITS`, `read(..., limits=)`, `sniff(..., limits=)`): the
`guard.MAX_*`, `MIN_INLINE_IMAGE`, `ZIP_RATIO_FLOOR` and `OPENSSL_TIMEOUT_S` constants are gone, and a consumer that
set one passes `Limits` with the same name in lower case; an `Archive` keeps the limits it was opened with.
0.2.0 reads PDFs and photos (`pages`, the `pdf` extra, `read(..., ocr=engine)`) and adds the `ocr_*`, `image_*` and
`pdf_*` locale keys, which a `Locale` made for 0.1.0 needs; 0.1.0 left PDFs and images to the caller with a note.
