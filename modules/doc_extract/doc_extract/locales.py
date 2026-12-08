"""Every word this package writes for a person, and how it writes a number, a date and a truth value. A reader never
holds a sentence: it names one by key, and the caller's `Locale` says it. `ENGLISH` and `ITALIAN` ship here; another
language is a `Locale` with the same keys, and one with a key missing is refused when it is made, not when a file
needs the sentence."""

from __future__ import annotations

import datetime
import functools
import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .guard import Problem

__all__ = ["ENGLISH", "ITALIAN", "KEYS", "Locale"]

_ENGLISH = {
    # The problems a reader raises (`guard.Problem`): why a file, or a part of it, was not read.
    "zip_damaged": "damaged ZIP archive",
    "zip_too_many_entries": "archive with too many files",
    "zip_too_large": "archive too large once unpacked",
    "zip_ratio": "archive with abnormal compression (zip bomb)",
    "zip_entry_unreadable": "unreadable archive entry",
    "file_password": "password-protected file",
    "file_too_large": "file too large",
    "xml_dtd": "XML with a DTD refused",
    "xml_too_many_elements": "XML with too many elements",
    "xml_too_deep": "XML nested too deep",
    "xml_too_large": "XML too large",
    "xml_empty": "empty XML",
    "heic_too_large": "HEIC image too large",
    "rtf_too_deep": "RTF with too many nested groups",
    "rtf_compressed_unreadable": "unreadable compressed RTF",
    "mail_too_deep": "message nested too deep",
    "msg_damaged": "damaged MSG",
    "envelope_unreadable": "unreadable envelope",
    "envelope_too_deep": "envelope nested too deep",
    "envelope_too_many": "envelope with too many elements",
    "envelope_unknown": "envelope of an unexpected type",
    "content_too_large": "content too large",
    "no_workbook": "workbook missing",
    "no_sheet": "no readable sheet",
    "no_presentation": "presentation missing",
    "no_slide": "no readable slide",
    "no_content": "content missing",
    "no_body": "document body missing",
    "nothing_readable": "no readable content",
    "converter_missing": "no converter available (LibreOffice)",
    "converter_timeout": "conversion stopped after {seconds} seconds",
    "converter_failed": "damaged or unconvertible file",
    # Notes on what a reading left out or approximated.
    "unknown_format": "unrecognized format",
    "damaged": "{label}: damaged or too large file",
    "unreadable": "{label}: file could not be read",
    "not_text": "file kept, content not readable as text",
    "protected": "password-protected file: not readable",
    "office_unsupported": "unsupported Office format: see the original",
    # The pages of a PDF or a photo (`pages`): page counts are written as digits, like a page number.
    "pdf_reader_missing": "PDF not read: the pdf extra (pypdfium2) is not installed",
    "pdf_password": "password-protected PDF",
    "pdf_damaged": "damaged or unreadable PDF",
    "pdf_pages_cut": "read the first {read} pages of {total}",
    "ocr_missing": "{pages} scanned pages not read (no OCR engine)",
    "ocr_pending": "OCR not finished in time: {pages} scanned pages still to read",
    "ocr_failed": "{pages} scanned pages not read (OCR failed)",
    "ocr_blank": "{pages} pages without readable text",
    "image_no_ocr": "image not read (no OCR engine)",
    "image_blank": "image without readable text; check the original",
    "image_pages_unread": "{pages} more pages of the image not read",
    "image_damaged": "damaged or unreadable image",
    "converted": "Converted to PDF with LibreOffice for reading: approximate layout",
    "text_cut": "Text cut beyond {chars} characters",
    "xml_invalid": "Invalid XML: read as text",
    "xml_cut": "XML cut: too much text",
    "csv_cell_too_long": "CSV with cells too long: read as text",
    "csv_malformed": "Malformed CSV: read as text",
    "csv_cut": "CSV cut: too many cells or too much text",
    "zip_listing": "ZIP archive with {count} files:\n{listing}",
    "zip_over_parts": "Archive beyond {parts} files: the rest not read",
    "zip_locked": "{count} password-protected files not read: {names}",
    "heic_missing": "HEIC reader not installed (pillow-heif)",
    "heic_converted": "HEIC photo converted to PNG for reading with OCR",
    "p7m_unopenable": ".p7m signed envelope cannot be opened",
    "p7m_unverified": "Digitally signed document: signature not verified",
    "tsd_empty": "time stamp without an enclosed document",
    "tsd_unverified": "Time stamp: validity not verified",
    "images_objects": "Embedded images or objects not transcribed: see the original",
    "charts_objects": "Embedded charts, images or objects not transcribed: see the original",
    "tracked_changes": "Revisions present: deleted text excluded; check the revisions in the original",
    "sheet_unread": "Sheet {name} not read (chart or missing reference)",
    "sheets_cut": "Sheet {name} and the following cut: too many cells or too much text",
    "hidden_sheets": "Hidden sheets present: {names}",
    "cell_comments": "Cell comments not read: see the original",
    "repeated_rows": "Identical rows repeated beyond {count} times: the extra copies are not written",
    "slide_missing": "Slide {number} not found in the file",
    "slides_cut": "Presentation cut at slide {number}: too much text",
    "rtf_unbalanced": "RTF with unbalanced groups: read what could be read",
    "rtf_unclosed": "RTF with unclosed groups: read what could be read",
    "forwarded_unextractable": "Forwarded message cannot be extracted",
    "attachment_too_large": "Attachment {name} too large: not read",
    "attachment_unreadable": "Attachment {name} not readable",
    "attachment_undecodable": "Attachment {name} cannot be decoded",
    "attachments_over": "Attachments beyond the limit: not read",
    "no_text": "Message without text",
    "msg_missing": "MSG reader not installed (olefile)",
    "msg_rtf_unreadable": "RTF body of the message not readable",
    "embedded_over": "Embedded message {name} beyond the limit: not read",
    "msg_ole_object": "Embedded OLE object {name} not read: see the original",
    "docx_sections": "DOCX: references are to text sections, not to Word's physical pages; layout not verified",
    "docx_revisions": "Word revisions present: deleted text excluded; check the revisions in the original",
    "docx_altchunk": "Embedded altChunk content not extracted",
    "hidden_text": "Hidden text present: kept and marked as hidden; check the original",
    "hidden_slides": "Hidden slides present: {numbers}",
    "hidden_cells": "Hidden rows or columns present in sheet {name}: kept and marked as hidden",
    "formula_unstored": "Sheet {name}: formulas without a stored result are shown as written, not computed",
    "text_unread": "Text present in the file was not read (unrecognized structure): see the original",
    "rtf_stopped": "RTF not read to its end: the rest is missing",
    "invoice_total_mismatch": "The amounts of the invoice add up to {computed}, the declared total is {declared}: "
                              "check the original",
    # Words written into the text itself: headings, labels, markers.
    "hidden": "hidden",
    "header": "Header",
    "footer": "Footer",
    "diagram": "Diagram",
    "slide_hidden": "Slide {number} (hidden)",
    "invoice_discount": "Discount",
    "invoice_surcharge": "Surcharge",
    "invoice_stamp": "Stamp duty",
    "invoice_rounding": "Rounding",
    "invoice_delivery": "Delivery note",
    "invoice_lines": "lines",
    "sheet": "Sheet: {name}",
    "sheet_hidden": "Sheet: {name} (hidden)",
    "sheet_empty": "(empty sheet)",
    "slide": "Slide {number}",
    "slide_empty": "(no text)",
    "speaker_notes": "Speaker notes: {notes}",
    "table": "Table",
    "note": "note",
    "comment": "comment",
    "note_or_comment": "Note or comment",
    "binary_data": "[binary data: {count} characters]",
    "mail_from": "From",
    "mail_to": "To",
    "mail_cc": "Cc",
    "mail_date": "Date",
    "mail_subject": "Subject",
    "mail_receipt": "Certified mail receipt: {receipt}",
    "mail_attachments": "Attachments: {names}",
    "embedded_message": "— embedded message: {subject} —",
    "no_subject": "(no subject)",
    # Names for what came without one, and how a note names a format.
    "name_document": "document",
    "name_content": "content",
    "name_file": "file-{number}",
    "name_attachment": "attachment",
    "name_numbered_attachment": "attachment-{number}",
    "name_forwarded": "forwarded message",
    "name_message": "message.eml",
    "label_file": "File",
    "label_eml": "E-mail",
    "label_m7m": ".m7m message",
    "label_zip": "ZIP archive",
    "label_heic": "HEIC image",
    "label_p7m": ".p7m signed envelope",
    "label_tsd": ".tsd time stamp",
}

_ITALIAN = {
    "zip_damaged": "archivio ZIP danneggiato",
    "zip_too_many_entries": "archivio con troppi file",
    "zip_too_large": "archivio troppo grande una volta decompresso",
    "zip_ratio": "archivio con compressione anomala (zip bomb)",
    "zip_entry_unreadable": "voce dell'archivio non leggibile",
    "file_password": "file protetto da password",
    "file_too_large": "file troppo grande",
    "xml_dtd": "XML con DTD rifiutato",
    "xml_too_many_elements": "XML con troppi elementi",
    "xml_too_deep": "XML con annidamento eccessivo",
    "xml_too_large": "XML troppo grande",
    "xml_empty": "XML vuoto",
    "heic_too_large": "immagine HEIC troppo grande",
    "rtf_too_deep": "RTF con troppi gruppi annidati",
    "rtf_compressed_unreadable": "RTF compresso non leggibile",
    "mail_too_deep": "messaggio con troppi livelli annidati",
    "msg_damaged": "MSG danneggiato",
    "envelope_unreadable": "busta non leggibile",
    "envelope_too_deep": "busta con annidamento eccessivo",
    "envelope_too_many": "busta con troppi elementi",
    "envelope_unknown": "busta di un tipo non previsto",
    "content_too_large": "contenuto troppo grande",
    "no_workbook": "cartella di lavoro assente",
    "no_sheet": "nessun foglio leggibile",
    "no_presentation": "presentazione assente",
    "no_slide": "nessuna diapositiva leggibile",
    "no_content": "contenuto assente",
    "no_body": "corpo del documento assente",
    "nothing_readable": "nessun contenuto leggibile",
    "converter_missing": "convertitore non installato (LibreOffice)",
    "converter_timeout": "conversione interrotta dopo {seconds} secondi",
    "converter_failed": "file danneggiato o non convertibile",
    "unknown_format": "formato non riconosciuto",
    "damaged": "{label}: file danneggiato o troppo grande",
    "unreadable": "{label}: file non leggibile",
    "not_text": "file conservato, contenuto non leggibile come testo",
    "protected": "file protetto da password: non leggibile",
    "office_unsupported": "formato Office non supportato: consultare l'originale",
    "pdf_reader_missing": "PDF non letto: manca l'estensione pdf (pypdfium2)",
    "pdf_password": "PDF protetto da password",
    "pdf_damaged": "PDF danneggiato o non leggibile",
    "pdf_pages_cut": "lette le prime {read} pagine su {total}",
    "ocr_missing": "{pages} pagine scansionate non lette (OCR non installato)",
    "ocr_pending": "OCR non concluso nel tempo: {pages} pagine scansionate ancora da leggere",
    "ocr_failed": "{pages} pagine scansionate non lette (OCR non riuscito)",
    "ocr_blank": "{pages} pagine senza testo leggibile",
    "image_no_ocr": "immagine non letta (OCR non installato)",
    "image_blank": "immagine senza testo leggibile; verificare l'originale",
    "image_pages_unread": "altre {pages} pagine dell'immagine non lette",
    "image_damaged": "immagine danneggiata o non leggibile",
    "converted": "Convertito con LibreOffice in PDF per la lettura: impaginazione approssimativa",
    "text_cut": "Testo troncato oltre {chars} caratteri",
    "xml_invalid": "XML non valido: letto come testo",
    "xml_cut": "XML troncato: troppo testo",
    "csv_cell_too_long": "CSV con celle troppo lunghe: letto come testo",
    "csv_malformed": "CSV non valido: letto come testo",
    "csv_cut": "CSV troncato: troppe celle o troppo testo",
    "zip_listing": "Archivio ZIP con {count} file:\n{listing}",
    "zip_over_parts": "Archivio oltre {parts} file: i seguenti non letti",
    "zip_locked": "{count} file protetti da password non letti: {names}",
    "heic_missing": "lettore HEIC non installato (pillow-heif)",
    "heic_converted": "Foto HEIC convertita in PNG per la lettura con OCR",
    "p7m_unopenable": "busta firmata .p7m non apribile",
    "p7m_unverified": "Documento firmato digitalmente: firma non verificata",
    "tsd_empty": "marca temporale senza documento incluso",
    "tsd_unverified": "Marca temporale: validità non verificata",
    "images_objects": "Immagini o oggetti incorporati non trascritti: consultare l'originale",
    "charts_objects": "Grafici, immagini o oggetti incorporati non trascritti: consultare l'originale",
    "tracked_changes": "Revisioni presenti: testo eliminato escluso; verificare le revisioni nell'originale",
    "sheet_unread": "Foglio {name} non letto (grafico o riferimento mancante)",
    "sheets_cut": "Foglio {name} e i seguenti troncati: troppe celle o troppo testo",
    "hidden_sheets": "Fogli nascosti presenti: {names}",
    "cell_comments": "Commenti alle celle non letti: consultare l'originale",
    "repeated_rows": "Righe identiche ripetute oltre {count} volte: le copie in eccesso non sono riportate",
    "slide_missing": "Diapositiva {number} non trovata nel file",
    "slides_cut": "Presentazione troncata alla diapositiva {number}: troppo testo",
    "rtf_unbalanced": "RTF con gruppi non bilanciati: letto il possibile",
    "rtf_unclosed": "RTF con gruppi non chiusi: letto il possibile",
    "forwarded_unextractable": "Messaggio inoltrato non estraibile",
    "attachment_too_large": "Allegato {name} troppo grande: non letto",
    "attachment_unreadable": "Allegato {name} non leggibile",
    "attachment_undecodable": "Allegato {name} non decodificabile",
    "attachments_over": "Allegati oltre il limite: non letti",
    "no_text": "Messaggio senza testo",
    "msg_missing": "lettore MSG non installato (olefile)",
    "msg_rtf_unreadable": "Corpo RTF del messaggio non leggibile",
    "embedded_over": "Messaggio incorporato {name} oltre il limite: non letto",
    "msg_ole_object": "Oggetto OLE incorporato {name} non letto: vedere l'originale",
    "docx_sections": "DOCX: riferimenti a sezioni testuali, non a pagine fisiche Word; impaginazione non verificata",
    "docx_revisions": "Revisioni Word presenti: testo eliminato escluso; verificare le revisioni nell'originale",
    "docx_altchunk": "Contenuto incorporato altChunk non estratto",
    "hidden_text": "Testo nascosto presente: riportato e segnalato come nascosto; verificare l'originale",
    "hidden_slides": "Diapositive nascoste presenti: {numbers}",
    "hidden_cells": "Righe o colonne nascoste presenti nel foglio {name}: riportate e segnalate come nascoste",
    "formula_unstored": "Foglio {name}: le formule senza risultato memorizzato sono riportate come scritte, non calcolate",
    "text_unread": "Testo presente nel file non letto (struttura non riconosciuta): consultare l'originale",
    "rtf_stopped": "RTF non letto fino in fondo: manca il resto",
    "invoice_total_mismatch": "Gli importi della fattura sommano {computed}, il totale dichiarato è {declared}: "
                              "verificare l'originale",
    "hidden": "nascosto",
    "header": "Intestazione",
    "footer": "Piè di pagina",
    "diagram": "Diagramma",
    "slide_hidden": "Diapositiva {number} (nascosta)",
    "invoice_discount": "Sconto",
    "invoice_surcharge": "Maggiorazione",
    "invoice_stamp": "Bollo",
    "invoice_rounding": "Arrotondamento",
    "invoice_delivery": "DDT",
    "invoice_lines": "linee",
    "sheet": "Foglio: {name}",
    "sheet_hidden": "Foglio: {name} (nascosto)",
    "sheet_empty": "(foglio vuoto)",
    "slide": "Diapositiva {number}",
    "slide_empty": "(senza testo)",
    "speaker_notes": "Note del relatore: {notes}",
    "table": "Tabella",
    "note": "nota",
    "comment": "commento",
    "note_or_comment": "Nota o commento",
    "binary_data": "[dati binari: {count} caratteri]",
    "mail_from": "Da",
    "mail_to": "A",
    "mail_cc": "Cc",
    "mail_date": "Data",
    "mail_subject": "Oggetto",
    "mail_receipt": "Ricevuta PEC: {receipt}",
    "mail_attachments": "Allegati: {names}",
    "embedded_message": "— messaggio incorporato: {subject} —",
    "no_subject": "(senza oggetto)",
    "name_document": "documento",
    "name_content": "contenuto",
    "name_file": "file-{number}",
    "name_attachment": "allegato",
    "name_numbered_attachment": "allegato-{number}",
    "name_forwarded": "messaggio inoltrato",
    "name_message": "messaggio.eml",
    "label_file": "File",
    "label_eml": "E-mail",
    "label_m7m": "Messaggio .m7m",
    "label_zip": "Archivio ZIP",
    "label_heic": "Immagine HEIC",
    "label_p7m": "Busta firmata .p7m",
    "label_tsd": "Marca temporale .tsd",
}

KEYS = frozenset(_ENGLISH)


def _fields(template: str) -> frozenset[str]:
    return frozenset(name for _, name, _, _ in string.Formatter().parse(template) if name is not None)


# The fields of a sentence that hold a count or a number, written as digits (grouped by thousands, or not).
_NUMBERS = frozenset(["chars", "count", "number", "pages", "parts", "read", "seconds", "total"])


@functools.lru_cache(maxsize=256)
def _shape(template: str) -> re.Pattern[str]:
    """`template` as a pattern: a field of `_NUMBERS` stands for a number, any other for any text of one character or
    more. So "fax.tiff: 2 pages..." is never "{pages} pages...", whose field a name cannot fill."""
    return re.compile("".join(re.escape(literal) + ("" if name is None else r"\d+(?:[.,'\u00a0\u202f ]\d{3})*"
                                                     if name in _NUMBERS else ".+?")
                              for literal, name, _, _ in string.Formatter().parse(template)), re.DOTALL)


@dataclass(frozen=True)
class Locale:
    """A language for the readers: `messages` holds a sentence for every key in `KEYS`, each with the same `{fields}`
    as the English one; `date` places "{day}", "{month}" and "{year}" (two, two and four digits). `zone` is the time
    zone a mail's date is shown in; None shows it as it was sent, with the offset it was sent at."""

    messages: Mapping[str, str]
    decimal: str = "."
    thousands: str = ","
    date: str = "{year}-{month}-{day}"
    true: str = "TRUE"
    false: str = "FALSE"
    zone: datetime.tzinfo | None = None

    def __post_init__(self) -> None:
        messages = MappingProxyType(dict(self.messages))
        if missing := KEYS - set(messages):
            raise ValueError(f"locale without the keys: {', '.join(sorted(missing))}")
        if wrong := sorted(k for k in KEYS if _fields(messages[k]) != _fields(_ENGLISH[k])):
            raise ValueError(f"locale with other fields than the English ones in: {', '.join(wrong)}")
        if _fields(self.date) != {"day", "month", "year"}:
            raise ValueError("a date needs {day}, {month} and {year}")
        object.__setattr__(self, "messages", messages)

    def say(self, key: str, **values: object) -> str:
        """The sentence `key`, its fields filled."""
        return self.messages[key].format(**values)

    def said(self, key: str, text: str) -> bool:
        """Whether `text` is the sentence `key` with any values in its fields: a caller keeping the notes of an earlier
        reading takes away the ones a later reading says again (`pages.ocr_notes`)."""
        return _shape(self.messages[key]).fullmatch(text) is not None

    def problem(self, problem: Problem) -> str:
        """Why a file was not read, as a person reads it."""
        return self.say(problem.key, **problem.values)

    def count(self, n: int) -> str:
        """A whole number with its thousands grouped: 6000000 -> "6,000,000" or "6.000.000"."""
        return f"{n:,}".replace(",", self.thousands)

    def number(self, shown: str) -> str:
        """A number Python formatted ("1,234.50") with this language's separators."""
        return shown.translate({ord(","): self.thousands, ord("."): self.decimal})

    def day(self, year: str, month: str, day: str) -> str:
        return self.date.format(year=year, month=month, day=day)

    def moment(self, when: datetime.datetime) -> str:
        """A date and its time to the minute, and the offset the time is told in when it has one: "05/03/2024 10:30
        (+01:00)", "(UTC)" for zero. A time with an offset is shown as sent, or in `zone` when the locale has one."""
        if when.utcoffset() is not None and self.zone is not None:
            when = when.astimezone(self.zone)
        text = f"{self.day(f'{when:%Y}', f'{when:%m}', f'{when:%d}')} {when:%H:%M}"
        if (offset := when.utcoffset()) is None:
            return text
        minutes = round(offset.total_seconds() / 60)
        hours, rest = divmod(abs(minutes), 60)
        shown = f"{'-' if minutes < 0 else '+'}{hours:02d}:{rest:02d}" if minutes else "UTC"
        return f"{text} ({shown})"


ENGLISH = Locale(_ENGLISH)
ITALIAN = Locale(_ITALIAN, decimal=",", thousands=".", date="{day}/{month}/{year}", true="VERO", false="FALSO")
