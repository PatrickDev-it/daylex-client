from __future__ import annotations

import asyncio
import base64
import io

import pytest

from daylex_server.agent.gates import GateCall, _grammar
from daylex_server.agent.runstate import Plan, RunState
from daylex_server.casefile.document_review import (
    DocumentReview,
    ReviewUnavailable,
    Unit,
    _issue,
    fingerprint,
    inspect_pdf,
    text_units,
)


def document(text="Ho riletto il documento."):
    return {"metadata": {"title": "Istanza"}, "pages": [
        {"id": "p", "title": "Istanza", "blocks": [{"id": "b", "type": "paragraph", "text": text}]}]}


def match(offset=3):
    return {"offset": offset, "length": 9, "message": "Possibile errore di battitura.",
            "rule": {"id": "MORFOLOGIK_RULE_IT_IT", "issueType": "misspelling"},
            "replacements": [{"value": "riflettuto"}]}


def test_utf16_and_literal_quotation_are_not_silently_changed():
    text = '😀 «rilettuto»'
    issue = _issue(Unit('/p', 1, text), match(4))
    assert issue['text'] == 'rilettuto'
    assert issue['protected'] and not issue['blocking']
    assert text == '😀 «rilettuto»'
    assert _issue(Unit('/p', 1, 'Ho rilettuto.'), match())['blocking']


def test_extracts_tables_bullets_and_titles_but_not_ids_or_image_bytes():
    doc = document()
    doc['pages'][0]['blocks'] += [
        {'type': 'table', 'columns': ['Parte'], 'rows': [['Il ricorrente']]},
        {'type': 'bullets', 'items': ['Prima richiesta']},
        {'type': 'image', 'caption': 'Documento allegato', 'data': 'secretbytes'},
        {'type': 'quote', 'text': 'rilettuto', 'author': 'Ciarlo'},
    ]
    units = text_units(doc)
    texts = [u.text for u in units]
    assert all(t in texts for t in ['Parte', 'Il ricorrente', 'Prima richiesta', 'Documento allegato'])
    assert 'secretbytes' not in texts and 'p' not in texts
    assert next(u for u in units if u.text == 'rilettuto').protected


def test_revision_changes_on_text_and_layout_not_dictionary_order():
    doc = document()
    assert fingerprint(doc) == fingerprint(dict(reversed(list(doc.items()))))
    assert fingerprint(doc) != fingerprint(document('Ho rilettuto il documento.'))
    changed = document()
    changed['pages'][0]['layout'] = 'twoColumn'
    assert fingerprint(doc) != fingerprint(changed)


def test_unconfigured_engine_and_oversize_never_count_as_pass():
    with pytest.raises(ReviewUnavailable):
        asyncio.run(DocumentReview('').review(document()))
    with pytest.raises(ReviewUnavailable):
        asyncio.run(DocumentReview('http://unused')._matches('x' * 19001))


def test_gate_reviews_only_the_export_and_preserves_old_draft_errors():
    seen = []
    class Engine(DocumentReview):
        async def _matches(self, text):
            seen.append(text)
            return [match(text.index('rilettuto'))] if 'rilettuto' in text else []

    def run(doc, args, name='replace_text'):
        plan = Plan(session_id='s', history=[], messages=[], prompt_tokens=0, trimmed=[], document=doc)
        call = GateCall(plan, RunState(messages=[]), name, args, [], None, None,
                        document_review=Engine('local'))
        return asyncio.run(_grammar(call))

    result = run(document(), {'find': 'riletto', 'replace': 'rilettuto'})
    assert result is None and not seen
    refused = run(document('Ho rilettuto il documento.'), {}, 'export_pdf')
    assert refused and 'rilettuto' in refused and 'riflettuto' not in refused
    assert run(document('Ho rilettuto il documento.'), {'format': 'docx'}, 'export_file') == refused
    assert run(document('Ho rilettuto il documento.'), {'find': 'rilettuto', 'replace': 'riletto'}) is None
    assert run(document('Ho rilettuto il documento.'), {'find': 'Istanza', 'replace': 'Ricorso'}) is None


def test_engine_down_refuses_the_export_only():
    class Down(DocumentReview):
        async def _matches(self, text):
            raise ReviewUnavailable("Verifica dell'italiano non disponibile.")

    def run(name, args):
        plan = Plan(session_id='s', history=[], messages=[], prompt_tokens=0, trimmed=[], document=document())
        call = GateCall(plan, RunState(messages=[]), name, args, [], None, None, document_review=Down('local'))
        return asyncio.run(_grammar(call))

    assert run('replace_text', {'find': 'riletto', 'replace': 'letto'}) is None
    assert run('export_pdf', {})


def _pdf(text, x=30):
    from reportlab.pdfgen.canvas import Canvas
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(595, 842))
    canvas.drawString(x, 800, text)
    canvas.save()
    return base64.b64encode(stream.getvalue()).decode()


def test_a_giant_page_is_reviewed_within_the_pixel_bound(monkeypatch):
    import pypdfium2 as pdfium
    from reportlab.pdfgen.canvas import Canvas

    from daylex_server.casefile.fascicolo import RENDER_MAX_PIXELS
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(14400, 14400))
    canvas.drawString(30, 800, 'Istanza Ho riletto il documento.')
    canvas.save()
    rendered = []
    render = pdfium.PdfPage.render
    monkeypatch.setattr(pdfium.PdfPage, "render",
                        lambda page, scale=1, **kw: rendered.append(page.get_size()[0] * scale) or render(page, scale=scale, **kw))
    result = inspect_pdf(document('Ho riletto il documento.'), base64.b64encode(stream.getvalue()).decode())
    assert rendered and rendered[0] ** 2 <= RENDER_MAX_PIXELS * 1.0001
    assert not [i for i in result['issues'] if 'visibile' in i]


def test_real_pdf_rejects_missing_text_and_off_page_characters():
    doc = document('Ho riletto il documento.')
    good = inspect_pdf(doc, _pdf('Istanza Ho riletto il documento.'))
    assert good['complete'] and good['pagesChecked'] == 1 and not good['issues']
    assert inspect_pdf(doc, _pdf('Istanza Testo diverso.'))['issues']
    assert inspect_pdf(doc, _pdf('Istanza Ho riletto il documento.', x=590))['issues']
    with pytest.raises(ReviewUnavailable):
        inspect_pdf(doc, 'not-base64')


@pytest.mark.parametrize(("layout", "theme", "prints_section"), [
    ("standard", {"base": "legal"}, False),
    ("standard", {}, True),
    ("cover", {}, False),
    ("standard", {"firstHeader": {}}, False),
    ("standard", {"base": "legal", "footer": {"right": "{sezione}"}}, True),
])
def test_outline_title_is_expected_only_when_the_page_prints_it(layout, theme, prints_section):
    doc = document()
    doc["theme"] = theme
    doc["pages"][0].update(title="Indice interno", layout=layout)
    pdf = _pdf("Istanza Ho riletto il documento.")
    issues = inspect_pdf(doc, pdf)["issues"]
    assert bool(issues) == prints_section
    assert all("/pages/0/title" in issue for issue in issues)
    assert not inspect_pdf(doc, _pdf("Indice interno Istanza Ho riletto il documento."))["issues"]
    assert any("/blocks/0/text" in issue for issue in inspect_pdf(doc, _pdf("Istanza Indice interno"))["issues"])


def test_printed_outline_uses_the_regular_header_after_the_first_page():
    doc = document()
    doc["theme"] = {"firstHeader": {}}
    doc["pages"].append(dict(doc["pages"][0], title="Seconda sezione"))
    titles = {u.path for u in text_units(doc, printed_only=True)}
    assert "/pages/0/title" not in titles and "/pages/1/title" in titles
    assert "/pages/0/title" in {u.path for u in text_units(doc)}


def test_authenticated_endpoint_cannot_return_a_pass_when_engine_is_down(monkeypatch):
    from types import SimpleNamespace

    from fastapi.testclient import TestClient
    from test_config import deploy_env

    from daylex_server import app as api
    from daylex_server.kit.config import Settings
    from daylex_server.protocol import DOCUMENT_REVIEW_PATH

    token = 't' * 40
    app = api.create_app()
    app.state.settings = Settings.from_env(deploy_env(API_TOKEN=token))
    app.state.runs = SimpleNamespace(dispatcher=SimpleNamespace(document_review=DocumentReview('')))
    client = TestClient(app)
    assert client.post(DOCUMENT_REVIEW_PATH, json={'document': document()}).status_code == 401
    result = client.post(DOCUMENT_REVIEW_PATH, headers={'Authorization': 'Bearer ' + token},
                         json={'document': document()})
    assert result.status_code == 503 and 'non configurata' in result.json()['detail']
    assert not app.state.review_capacity.holders


def test_legal_latin_is_kept_as_a_whole_expression_not_as_blanket_exemption():
    data = match(0)
    data['length'] = 5
    assert not _issue(Unit('/p', 1, 'fumus boni iuris'), data)['blocking']
    assert _issue(Unit('/p', 1, 'fumus scritto senza contesto'), data)['blocking']


def spelled(text, token, start=0):
    data = match(text.index(token, start))
    data['length'] = len(token)
    return _issue(Unit('/p', 1, text), data)


def test_the_titles_and_latin_of_a_legal_letter_do_not_stop_its_export():
    """The Italian speller flags «tempore», «sig» and «nunc»: a letter that writes them is still exported, and the
    same word outside the expression is still a slip."""
    letter = ("Spett.le Edilnord S.r.l., in persona del legale rappresentante pro tempore. Scrivo per conto del "
              "sig. Mario Rossi e della sig.ra Anna Neri, con effetto ex nunc ai sensi dell'art. 2-quater.")
    title = letter.index("sig.ra")
    for token, start in (("tempore", 0), ("sig", 0), ("sig", title), ("ra", title), ("nunc", 0), ("quater", 0)):
        assert not spelled(letter, token, start)['blocking'], token
    assert spelled("il tempore è scaduto", "tempore")['blocking']
    assert spelled("il sig Rossi", "sig")['blocking']


def test_pdf_comparison_preserves_literal_symbols_and_removes_only_paired_styles():
    from daylex_server.casefile.document_review import printed_inline
    assert printed_inline(r"A ==__(nota)__== dopo **fine**. *x*") == "A (nota) dopo fine. x"
    assert printed_inline(r"A \*x\* === ____ == x") == "A *x* === ____ == x"


def test_review_ignores_only_invisible_style_delimiters_at_utf16_offsets():
    class Engine(DocumentReview):
        async def _matches(self, text):
            if "**" not in text:
                return []
            return [match(3) | {"length": 2}, match(5), match(14) | {"length": 2}, match(22) | {"length": 2}]

    result = asyncio.run(Engine("local").review(document("😀 **rilettuto** poi  **")))
    assert [(issue["text"], issue["blocking"]) for issue in result["issues"]] == [("rilettuto", True), ("**", True)]
