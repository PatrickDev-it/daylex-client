"""The case file reads every format through `doc_extract` (rfc/051, rfc/061): the readers are tested in the module;
here, what Daylex binds to them — the Italian words, the Word limits and the LibreOffice each machine keeps."""

import os
from pathlib import Path

import pytest
from doc_extract import samples as fx

from daylex_server.casefile import formats

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def test_every_format_is_read_in_italian():
    out = formats.read("xlsx", "spese.xlsx", fx.xlsx())
    assert out.units[0] == "Foglio: Spese\nData;Importo;Causale\n01/01/2024;1.234,50 €;Acconto\n7;;Rossi & Bianchi\nVERO;;25%"
    assert out.notes == ["Fogli nascosti presenti: Bozza"]


def test_a_word_file_keeps_its_sections_and_tables_and_its_markers_are_never_its_words():
    table = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    data = fx.build_zip({"[Content_Types].xml": "<Types/>",
                         "word/document.xml": f"<w:document {_W}><w:body><w:p><w:r><w:t>Testo</w:t></w:r></w:p>{table}</w:body></w:document>"})
    found = formats.read_docx(data)
    assert found.text == "[word/document.xml]\nTesto\n[Tabella]\na | b"
    assert found.complete
    assert formats.docx_tables(data) == [[["a", "b"]]]
    assert formats.MARKER.findall(found.text) == ["[word/document.xml]", "[Tabella]"]


def test_a_word_file_past_the_xml_limit_is_a_problem(monkeypatch):
    monkeypatch.setattr(formats, "MAX_DOCX_XML_BYTES", 10)
    data = fx.build_zip({"[Content_Types].xml": "<Types/>",
                         "word/document.xml": f"<w:document {_W}><w:body><w:p><w:r><w:t>x</w:t></w:r></w:p></w:body></w:document>"})
    for call in (formats.read_docx, formats.docx_tables):
        with pytest.raises(formats.Problem, match="^xml_too_large$"):
            call(data)


def test_the_converter_is_found_by_the_variable_then_the_workstation_then_the_path(tmp_path, monkeypatch):
    program = tmp_path / "soffice-here"
    program.write_text("")
    monkeypatch.setenv("SOFFICE", str(program))
    assert formats.soffice_path() == str(program)
    monkeypatch.setenv("SOFFICE", str(tmp_path / "missing"))
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "nowhere"))
    on_path = tmp_path / ("soffice.exe" if os.name == "nt" else "soffice")
    on_path.write_text("")
    on_path.chmod(0o755)
    assert Path(formats.soffice_path() or "").name.lower() == on_path.name
    toolchain = tmp_path / "Daylex" / "toolchains" / "libreoffice" / "program"
    toolchain.mkdir(parents=True)
    (toolchain / "soffice.exe").write_text("")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert formats.soffice_path() == str(toolchain / "soffice.exe")


def test_the_converter_carries_the_daylex_deadline_and_the_profile_kept_beside_the_toolchain(tmp_path, monkeypatch):
    monkeypatch.delenv("SOFFICE_PROFILE_TEMPLATE", raising=False)
    program = tmp_path / "toolchains" / "libreoffice" / "program" / "soffice.exe"
    program.parent.mkdir(parents=True)
    program.write_text("")
    monkeypatch.setenv("SOFFICE", str(program))
    assert formats.converter() == formats.LibreOffice(str(program), None, formats.SOFFICE_TIMEOUT_S)
    (tmp_path / "toolchains" / "lo-profile-template" / "user").mkdir(parents=True)
    assert formats.converter().profile_template == str(tmp_path / "toolchains" / "lo-profile-template")
    given = tmp_path / "given"
    (given / "user").mkdir(parents=True)
    monkeypatch.setenv("SOFFICE_PROFILE_TEMPLATE", str(given))
    assert formats.converter().profile_template == str(given)


def test_every_file_goes_through_the_same_converter_so_its_two_slots_limit_them_all(tmp_path, monkeypatch):
    program = tmp_path / "soffice"
    program.write_text("")
    monkeypatch.setenv("SOFFICE", str(program))
    assert formats.converter() is formats.converter()  # a new one per file would give each its own two slots
    other = tmp_path / "other"
    other.write_text("")
    monkeypatch.setenv("SOFFICE", str(other))
    assert formats.converter() is not None and formats.converter().program == str(other)


def test_without_a_converter_the_old_formats_say_so_in_italian(monkeypatch):
    monkeypatch.delenv("SOFFICE", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("PATH", "")
    assert formats.converter() is None
    for name, stream, label in (("a.doc", "WordDocument", "DOC"), ("a.xls", "Workbook", "XLS"), ("a.ppt", "PowerPoint Document", "PPT")):
        out = formats.read(formats.sniff(name, fx.cfb({stream: bytes(5000)})), name, fx.cfb({stream: bytes(5000)}))
        assert out.notes == [f"{label}: convertitore non installato (LibreOffice)"]
        assert not out.complete and not out.parts


def test_the_converter_found_is_the_one_that_runs(tmp_path, monkeypatch):
    script = '''
import pathlib, sys
args = sys.argv[1:]
outdir = pathlib.Path(args[args.index("--outdir") + 1])
(outdir / (pathlib.Path(args[-1]).stem + ".pdf")).write_bytes(b"%PDF-1.4 converted")
'''
    monkeypatch.setenv("SOFFICE", fx.fake_soffice(tmp_path, script))
    out = formats.read("doc", "verbale.doc", fx.cfb({"WordDocument": bytes(5000)}))
    assert out.parts == [("verbale.pdf", "application/pdf", b"%PDF-1.4 converted")]
    assert out.notes == ["Convertito con LibreOffice in PDF per la lettura: impaginazione approssimativa"]
