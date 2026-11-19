import io
import zipfile

from paperagent_server.casefile.fascicolo import Store, _docx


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

    from paperagent_server.agent.runstate import Plan, RunState
    from paperagent_server.agent.source_review import review_claims
    store = Store(str(tmp_path))
    a = store.add("s", "uno.txt", "text/plain", b"Pagamento eseguito.")
    store.add("s", "due.txt", "text/plain", b"Pagamento contestato.")
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                doc_names={1: "uno.txt", 2: "due.txt"}, passages="[uno.txt, p. 1]\nPagamento eseguito.")
    state = RunState(messages=[])
    result = asyncio.run(review_claims("Ho esaminato integralmente il fascicolo.", plan, state, store, None))
    assert any("Esame integrale non dimostrato" in r.reason for r in result)
    from paperagent_server.casefile.provenance import ClaimStatus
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
    from paperagent_server.casefile.text_quality import issue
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
    from paperagent_server.casefile.references import evidence_notation, source_links
    sha = 'a' * 64
    value = source_links('[atto.docx, p. 2]', {'atto.docx': sha}, {'atto.docx': 'section'})
    assert 'sezione 2' in value and 'unit=section' in value
    assert evidence_notation(value, {'atto.docx': sha}) == '[atto.docx, p. 2]'


def test_coverage_gate_does_not_treat_a_single_page_as_whole_case():
    from paperagent_server.casefile.coverage import attests_full_review
    assert not attests_full_review('Ho letto integralmente la pagina 2 del ricorso.')
    assert attests_full_review('Ho letto integralmente tutti i documenti.')


def test_low_confidence_ocr_retries_once_with_shared_budget(monkeypatch):
    from types import SimpleNamespace

    from paperagent_server.casefile import ocr
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs['timeout']))
        score = 30 if len(calls) == 1 else 80
        return SimpleNamespace(returncode=0, stdout=(
            'level\tpage_num\tblock_num\tpar_num\tline_num\tconf\ttext\n'
            f'5\t1\t1\t1\t1\t{score}\tAtto\n').encode())
    monkeypatch.setattr(ocr.subprocess, 'run', run)
    result = ocr.recognize(b'image')
    assert result.mean_confidence == 80 and len(calls) == 2
    assert calls[0][0][-2] == '1' and calls[1][0][-2] == '6'
    assert calls[1][1] <= calls[0][1] <= ocr.PAGE_TIMEOUT_S
    assert ocr.OcrResult('Atto', 'read', 30, 1).quality(1)['status'] == 'uncertain'
