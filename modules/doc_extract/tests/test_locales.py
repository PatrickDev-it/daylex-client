"""Every word comes from the caller's locale: the catalogue is complete and used, a broken locale is refused when it
is made, and the same file reads in English and in Italian with only the words, numbers and dates changed."""

import re
from pathlib import Path

import pytest

from doc_extract import ENGLISH, ITALIAN, KEYS, Locale, Refused, docx, formats
from doc_extract import samples as fx

SOURCE = Path(__file__).resolve().parents[1] / "doc_extract"


def _keys_in_source() -> set[str]:
    found: set[str] = set()
    for path in SOURCE.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        found |= set(re.findall(r"""(?:say|Refused|Damaged|Problem|_said)\(\s*['"]([a-z0-9_]+)['"]""", text))
        found |= set(re.findall(r'''"(label_[a-z0-9]+|mail_[a-z]+)"''', text))
        found |= set(re.findall(r"""heading\(\s*\w+,\s*['"]([a-z_]+)['"]""", text))  # marks.heading(loc, "header")
    return found


def test_every_key_the_readers_name_is_in_the_catalogue_and_every_entry_is_used():
    used = _keys_in_source()
    assert used - KEYS == set()
    assert KEYS - used == set()


def test_the_two_shipped_languages_have_the_same_keys():
    assert set(ENGLISH.messages) == set(ITALIAN.messages) == KEYS


def test_a_locale_missing_a_key_or_a_field_is_refused_when_it_is_made():
    with pytest.raises(ValueError, match="without the keys: zip_damaged"):
        Locale({k: v for k, v in ENGLISH.messages.items() if k != "zip_damaged"})
    with pytest.raises(ValueError, match="other fields .* text_cut"):
        Locale({**ENGLISH.messages, "text_cut": "Text cut beyond {limit} characters"})
    with pytest.raises(ValueError, match="day"):
        Locale(ENGLISH.messages, date="{year}-{month}")
    with pytest.raises(TypeError):
        ENGLISH.messages["zip_damaged"] = "changed"  # type: ignore[index]


def test_a_problem_is_a_key_for_logs_and_a_sentence_for_a_person():
    problem = Refused("converter_timeout", seconds=2)
    assert str(problem) == "converter_timeout"
    assert ENGLISH.problem(problem) == "conversion stopped after 2 seconds"
    assert ITALIAN.problem(problem) == "conversione interrotta dopo 2 secondi"


def test_a_sentence_is_known_again_whatever_values_fill_it():
    # 0.7.0, for a caller that replaces the counts an earlier reading said instead of piling up a note per reading.
    note = ITALIAN.say("ocr_failed", pages=120)
    assert ITALIAN.said("ocr_failed", note) and ITALIAN.said("ocr_failed", ITALIAN.say("ocr_failed", pages=4950))
    assert not ITALIAN.said("ocr_blank", note) and not ENGLISH.said("ocr_failed", note)
    assert not ITALIAN.said("ocr_failed", "fax.tiff: " + note)  # a note on a file inside another names it: not this one
    assert ITALIAN.said("ocr_missing", ITALIAN.say("ocr_missing", pages=3))  # its brackets are text, not a pattern
    assert ITALIAN.said("zip_listing", ITALIAN.say("zip_listing", count=2, listing="a.pdf\nb.pdf"))


def test_numbers_dates_and_truth_values_follow_the_locale():
    data = fx.xlsx()
    english = formats.read("xlsx", "a.xlsx", data)
    italian = formats.read("xlsx", "a.xlsx", data, locale=ITALIAN)
    assert english.units[0] == "Sheet: Spese\nData;Importo;Causale\n2024-01-01;1,234.50 €;Acconto\n7;;Rossi & Bianchi\nTRUE;;25%"
    assert italian.units[0] == "Foglio: Spese\nData;Importo;Causale\n01/01/2024;1.234,50 €;Acconto\n7;;Rossi & Bianchi\nVERO;;25%"
    assert english.units[2] == "Sheet: Bozza (hidden)\nsegreto"
    assert english.notes == ["Hidden sheets present: Bozza"]
    assert ENGLISH.count(6_000_000) == "6,000,000" and ITALIAN.count(6_000_000) == "6.000.000"


def test_a_mail_header_block_is_written_in_the_locale():
    english = formats.read("eml", "mail.eml", fx.eml())
    italian = formats.read("eml", "mail.eml", fx.eml(), locale=ITALIAN)
    assert [line.split(":")[0] for line in english.text.splitlines()[:4]] == ["From", "To", "Cc", "Date"]
    assert [line.split(":")[0] for line in italian.text.splitlines()[:4]] == ["Da", "A", "Cc", "Data"]
    assert re.search(r"^Date: \d{4}-\d\d-\d\d \d\d:\d\d \([+-]\d\d:\d\d\)$", english.text, re.MULTILINE)
    assert re.search(r"^Data: \d\d/\d\d/\d{4} \d\d:\d\d \([+-]\d\d:\d\d\)$", italian.text, re.MULTILINE)


def test_a_word_file_is_read_by_its_own_reader_with_markers_in_the_locale():
    table = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    data = fx.docx(f"<w:p><w:r><w:t>Testo</w:t></w:r><w:r><w:footnoteReference w:id=\"2\"/></w:r></w:p>{table}",
                 ("word/media/image1.png", fx.PNG))
    assert formats.sniff("a.docx", data) == "docx"
    english = formats.read("docx", "a.docx", data)
    assert english.text == "[word/document.xml]\nTesto [note 2]\n[Table]\na | b"
    assert english.notes[0].startswith("DOCX: references are to text sections")
    assert english.complete and english.omitted == ("image",)  # an image is left out; the text is all there (rfc/107)
    italian = docx.read(data, locale=ITALIAN)
    assert italian.text == "[word/document.xml]\nTesto [nota 2]\n[Tabella]\na | b"
    assert docx.tables(data) == [[["a", "b"]]]
    assert docx.markers(ITALIAN).findall(italian.text) == ["[word/document.xml]", "[Tabella]"]
    assert docx.markers().findall(english.text) == ["[word/document.xml]", "[Table]"]


def test_a_broken_word_file_is_a_problem_and_never_a_parser_error():
    with pytest.raises(Refused, match="^xml_dtd$"):
        docx.read(fx.docx("", prolog='<!DOCTYPE x [<!ENTITY a "b">]>'))
    for broken in (b"PK\x03\x04 not a zip", fx.build_zip({"other.xml": "<a/>"}), fx.docx("<w:p>")):
        with pytest.raises(ValueError) as caught:
            docx.read(broken)
        assert caught.value.__class__.__name__ == "Damaged"


def test_the_xml_limit_of_a_word_file_is_the_callers():
    data = fx.docx("<w:p><w:r><w:t>x</w:t></w:r></w:p>")
    with pytest.raises(Refused, match="^xml_too_large$"):
        docx.read(data, max_xml=10)
    with pytest.raises(Refused, match="^xml_too_large$"):
        docx.tables(data, max_xml=10)
