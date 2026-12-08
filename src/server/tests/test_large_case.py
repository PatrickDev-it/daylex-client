import dataclasses
import io
import time
import zipfile

import pytest
from doc_extract import LIMITS, guard
from doc_extract.quality import issue

from daylex_server.casefile import formats
from daylex_server.casefile.fascicolo import Store, _docx, extract

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _word(body: str, prolog: str = "", encoding: str = "utf-8") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", (prolog + f"<w:document {W_NS}><w:body>{body}</w:body></w:document>")
                   .encode(encoding))
    return out.getvalue()


def test_equal_text_different_bytes_are_distinct_evidence(tmp_path):
    store = Store(str(tmp_path))
    data = ("Dichiarazione del testimone: consegna avvenuta. " * 20).encode()
    a = store.add("s", "prima.txt", "text/plain", data)
    b = store.add("s", "seconda.txt", "text/plain", data + b"\n")
    assert a["index"] != b["index"]
    assert a["sourceId"] != b["sourceId"]
    assert store.source("s", "sha256:" + b["sourceId"])["name"] == "seconda.txt"


def test_docx_notes_and_table_survive_without_claiming_physical_pages():
    out = io.BytesIO()
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f'<w:document {ns}><w:body><w:tbl><w:tr>'
                   '<w:tc><w:p><w:r><w:t>Importo</w:t></w:r></w:p></w:tc>'
                   '<w:tc><w:p><w:r><w:t>900 euro</w:t></w:r></w:p></w:tc>'
                   '</w:tr></w:tbl></w:body></w:document>')
        z.writestr("word/footnotes.xml", f'<w:footnotes {ns}><w:footnote w:id="1"><w:p>'
                   '<w:r><w:t>Pagamento contestato</w:t></w:r></w:p></w:footnote></w:footnotes>')
    result = _docx(out.getvalue())
    assert "Pagamento contestato" in "\n".join(result.pages)
    assert "Importo | 900 euro" in "\n".join(result.pages)
    assert result.sections


def test_global_attestation_is_gated_on_actual_document_delivery(tmp_path):
    import asyncio

    from daylex_server.agent.runstate import Plan, RunState
    from daylex_server.agent.source_review import review_claims
    store = Store(str(tmp_path))
    a = store.add("s", "uno.txt", "text/plain", b"Pagamento eseguito.")
    store.add("s", "due.txt", "text/plain", b"Pagamento contestato.")
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                doc_names={1: "uno.txt", 2: "due.txt"}, passages="[uno.txt, p. 1]\nPagamento eseguito.")
    state = RunState(messages=[])
    result = asyncio.run(review_claims("Ho esaminato integralmente il fascicolo.", plan, state, store, None))
    assert any("Esame integrale non dimostrato" in r.reason for r in result)
    from daylex_server.casefile.provenance import ClaimStatus
    negative = asyncio.run(review_claims("Non ho esaminato integralmente il fascicolo.", plan, state, store, None))
    assert not any(r.status == ClaimStatus.UNSUPPORTED for r in negative)
    assert store.review_coverage("s", {(a["index"], 1): ["Pagamento eseguito."]}) == (False, 1)


def test_evidence_after_old_prefix_and_targeted_citations(tmp_path):
    store = Store(str(tmp_path))
    store.add("s", "lungo.txt", "text/plain", ("Contesto ripetuto. " * 90000).encode())
    store.add("s", "finale.txt", "text/plain", b"Penale espressa di 8701 euro.")
    assert "8701" in store.evidence("s")
    selected = store.cited_pages("s", "Penale di 8701 euro [finale.txt, p. 1].")
    assert len(selected) == 1 and selected[0][1] == "finale.txt"


def test_corrupt_long_text_layer_is_not_accepted_by_length():
    assert issue("\ufffd" * 200) == "corrupt_encoding"
    assert issue("Il giudice dispone la fissazione dell'udienza di discussione.") == ""


def test_delivery_intervals_are_versioned_but_never_reused_as_current_understanding(tmp_path):
    import json
    store = Store(str(tmp_path))
    store.add("s", "atto.txt", "text/plain", b"ABCD EFGH")
    fragments = {(1, 1): ["ABCD ", "D EFGH"]}
    assert store.review_coverage("s", fragments) == (True, 0)
    store.record_delivery("s", fragments)
    with store._case("s") as db:
        row = db.execute("SELECT page_sha,intervals FROM deliveries").fetchone()
        assert len(row[0]) == 64 and json.loads(row[1]) == [[0, 9]]
    assert store.review_coverage("s", {}) == (False, 1)


def test_analysis_selection_recovers_tail_without_loading_full_corpus(tmp_path):
    store = Store(str(tmp_path))
    store.add("s", "lungo.txt", "text/plain", ("Informazione iniziale. " * 5000).encode())
    store.add("s", "ultimo.txt", "text/plain", b"Prova finale: ricevuta di 7890 euro.")
    selected = store.analysis_pages("s", "[ultimo.txt, p. 1]\nProva finale", 1200)
    assert sum(len(p[3]) for p in selected) <= 1200
    assert selected[0][1] == "ultimo.txt"


def test_docx_public_link_names_sections():
    from daylex_server.casefile.references import evidence_notation, source_links
    sha = 'a' * 64
    value = source_links('[atto.docx, p. 2]', {'atto.docx': sha}, {'atto.docx': 'section'})
    assert 'sezione 2' in value and 'unit=section' in value
    assert evidence_notation(value, {'atto.docx': sha}) == '[atto.docx, p. 2]'


def test_coverage_gate_does_not_treat_a_single_page_as_whole_case():
    from daylex_server.casefile.coverage import attests_full_review
    assert not attests_full_review('Ho letto integralmente la pagina 2 del ricorso.')
    assert attests_full_review('Ho letto integralmente tutti i documenti.')


def test_an_ocr_page_missing_a_region_is_to_be_checked_on_the_original(monkeypatch):
    from doc_extract import Page

    from daylex_server.casefile import fascicolo, ocr
    answers = iter([ocr.OcrResult('Atto', 'read', None, 1, ocr.UNREAD_REGIONS), ocr.OcrResult('Atto', 'read', None, 1)])
    monkeypatch.setattr(ocr, 'read_page', lambda image: next(answers))
    assert fascicolo._worker(b'png').status == 'uncertain'
    whole = fascicolo._worker(b'png')
    assert fascicolo._quality(Page(1, whole.text, 'ocr', whole.status, 4, whole.reason, whole.confidence)) == {
        'page': 1, 'method': 'ocr', 'status': 'read', 'confidence': None, 'chars': 4, 'reason': ''}


def test_an_ocr_page_has_its_identifiers_checked_before_the_case_file_keeps_it(monkeypatch):
    from daylex_server.casefile import fascicolo, ocr
    answers = iter([ocr.OcrResult('IBAN IT95 0027 6767 2372 2722 0728 580', 'read', None, 1),  # the CIN letter O read 0
                    ocr.OcrResult('IBAN IT96 O027 6767 2372 2722 0728 580', 'read', None, 1)])
    monkeypatch.setattr(ocr, 'read_page', lambda image: next(answers))
    fixed, wrong = fascicolo._worker(b'png'), fascicolo._worker(b'png')
    assert (fixed.text, fixed.status) == ('IBAN IT95 O027 6767 2372 2722 0728 580', 'read')
    assert (wrong.status, wrong.reason) == ('uncertain', 'unverified_identifier')


# A Word file's XML is parsed within the module's limits (rfc/096), the depth one among them: these two files are deeper
# than its default of 128, so the reader's walk (linear, no recursion) is tested with the limit raised, and the default
# is tested to refuse them.
DEEPER = dataclasses.replace(LIMITS, max_xml_depth=30_000)


def test_paragraphs_nested_in_a_cell_are_read_once_in_linear_time():
    # Audit 20-11: each nested paragraph was read again with all the ones inside it, 9 s for 8000 levels in 402 bytes.
    n = 20_000
    data = _word("<w:tbl><w:tr><w:tc>" + "<w:p>" * n + "<w:r><w:t>Importo</w:t></w:r>" + "</w:p>" * n
                 + "</w:tc></w:tr></w:tbl>")
    started = time.perf_counter()
    with guard.within(DEEPER):
        result = _docx(data)
    assert time.perf_counter() - started < 2
    assert " ".join(result.pages).count("Importo") == 1


def test_a_body_nested_deeper_than_python_recursion_is_read():
    data = _word("<w:sdt><w:sdtContent>" * 5000 + "<w:p><w:r><w:t>Atto</w:t></w:r></w:p>"
                 + "</w:sdtContent></w:sdt>" * 5000)
    with guard.within(DEEPER):
        assert "Atto" in " ".join(_docx(data).pages)
        assert formats.docx_tables(data) == []


def test_a_body_nested_past_the_xml_depth_limit_is_refused_with_the_damaged_note():
    data = _word("<w:sdt><w:sdtContent>" * 5000 + "<w:p><w:r><w:t>Atto</w:t></w:r></w:p>"
                 + "</w:sdtContent></w:sdt>" * 5000)
    started = time.perf_counter()
    result = _docx(data)
    assert time.perf_counter() - started < 2
    assert result.pages == [] and result.notes == ["DOCX danneggiato o troppo grande"]
    with pytest.raises(formats.Problem, match="^xml_too_deep$"):
        formats.docx_tables(data)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_a_word_part_with_a_dtd_is_refused_before_parsing(encoding):
    prolog = f'<?xml version="1.0" encoding="{encoding.upper()}"?><!DOCTYPE w:document [<!ENTITY a "Espanso">]>'
    result = _docx(_word("<w:p><w:r><w:t>&a;</w:t></w:r></w:p>", prolog, encoding))
    assert result.pages == [] and result.notes == ["DOCX danneggiato o troppo grande"]


def test_a_zip_without_a_word_body_is_not_called_a_damaged_docx(monkeypatch):
    """A spreadsheet goes to the spreadsheet reader (rfc/051): one it cannot parse is said to be a damaged XLSX."""
    monkeypatch.setattr(formats, "soffice_path", lambda: None)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
    assert extract("conti.xlsx", "", out.getvalue()).notes == ["XLSX: convertitore non installato (LibreOffice)"]
