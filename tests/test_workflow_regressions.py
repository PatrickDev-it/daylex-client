"""Actual Ciarlo failure mechanisms, plus contrasts that must remain rejected."""
import pytest
from test_runs import DOC, _run

from paperagent_server.agent.critique import claim_problems


@pytest.mark.parametrize("reply", [
    "Non ho modificato nulla nel documento.",
    "Non ho ancora corretto il documento.",
    "Ho corretto solo la citazione nella risposta, senza modificare il documento.",
    "Il contratto è già presente tra gli allegati.",
    "Non è stato modificato il blocco 2 di pagina 1.",
])
def test_no_false_edit_claim(reply):
    assert claim_problems(reply, [], True) == {}


@pytest.mark.parametrize("reply", [
    "Ho corretto il documento.",
    "Il documento è stato aggiornato.",
    "Non ho modificato il titolo, ma ho corretto il blocco 2.",
])
def test_real_edit_claim_without_receipt_is_still_caught(reply):
    assert "no_edit" in claim_problems(reply, [], True)


def test_repair_keeps_current_question_and_does_not_invite_edits(tmp_path):
    prompt = "Spiegami cosa chiede questo documento."
    _, _, model = _run(tmp_path, prompt, [
        ("text", "Ho modificato il documento."),
        ("text", "Il documento richiede il pagamento del credito.")], DOC)
    repair = model.requests[1][-1]["content"]
    assert prompt in repair
    assert "Fai ora con gli strumenti le modifiche" not in repair


def test_repeated_bad_citation_never_becomes_a_success(tmp_path):
    bad = "Il documento chiede una discussione [inesistente.pdf, p. 1]."
    events, log, _ = _run(tmp_path, "Spiegami l'istanza", [("text", bad)] * 4, DOC)
    assert not any(e.get("text") == bad for e in events)
    assert any(e['type'] == 'error' for e in events)
    assert log['outcome'] == 'stuck'
    assert log['repairAttempts']['reply_provenance'] == 2


def test_explanation_cannot_apply_an_unrequested_write(tmp_path):
    events, log, _ = _run(tmp_path, "Spiegami cosa chiede il documento", [
        ("tools", [("update_block", {"page": 1, "block": 1,
                                    "content": {"type": "paragraph", "text": "Testo modificato"}})]),
        ("text", "Il documento chiede il pagamento del credito.")], DOC)
    assert not any(e['type'] == 'tool_call' for e in events)
    assert log['refused']['read_only'] == 1


def test_capacity_releases_once_and_does_not_starve_other_holders():
    from paperagent_server.agent.capacity import Capacity
    capacity = Capacity(total=2, per_holder=1)
    release_a = capacity.take('a')
    assert capacity.take('a') is None
    release_b = capacity.take('b')
    assert capacity.take('c') is None
    release_a()
    release_a()
    assert capacity.take('c') is not None
    assert capacity.take('d') is None
    release_b()


def test_intent_uses_injected_scheduler_without_main_model_fallback(tmp_path):
    from test_runs import ScriptedModel, _settings

    from paperagent_server.agent.runs import RunManager
    from paperagent_server.casefile.fascicolo import Store
    from paperagent_server.legal.library import Library
    dedicated = object()
    settings = _settings(tmp_path)
    manager = RunManager(settings, ScriptedModel([]), Library(settings.legal_db),
                         Store(settings.fascicoli_dir), intent_scheduler=dedicated)
    assert manager.intent.scheduler is dedicated
    assert manager.intent.scheduler is not manager.scheduler


def test_versioned_source_link_roundtrip_and_identity_tampering():
    from paperagent_server.casefile.references import evidence_notation, source_links
    ids = {'Istanza udienza.docx': 'a' * 64}
    text = 'La fonte [Istanza udienza.docx, p. 1-2].'
    link = source_links(text, ids)
    assert 'daylex-source://' in link and 'pagina 1' in link
    assert evidence_notation(link, ids) == text
    assert 'riferimento non valido' in evidence_notation(link.replace('a' * 64, 'b' * 64), ids)


def test_page_range_checks_the_entire_range():
    from paperagent_server.casefile.provenance import ClaimStatus, validate_claims
    from paperagent_server.kit.evidence import Evidence, EvidenceSet, Origin
    pages = (Evidence.of(Origin.CASE_DOCUMENT, 'Istanza di udienza.', name='istanza.docx', page=1),)
    result = validate_claims('Istanza [istanza.docx, pp. 1-3]', EvidenceSet(pages), pages)
    assert any(r.status == ClaimStatus.UNSUPPORTED for r in result)


def test_repairs_replace_stale_candidates_but_preserve_tool_receipts():
    from types import SimpleNamespace

    from paperagent_server.agent.repair import replace_candidate
    from paperagent_server.agent.runstate import Plan
    plan: Plan = SimpleNamespace(request='Spiega il contenuto', prompt='', doc_names={})
    messages = [{'role': 'user', 'content': plan.request}]
    replace_candidate(messages, plan, 'prima bozza', 'prima anomalia')
    replace_candidate(messages, plan, 'seconda bozza', 'seconda anomalia')
    assert len(messages) == 3
    assert 'prima bozza' not in str(messages)
    receipt = {'role': 'tool', 'tool_call_id': '1', 'content': 'applied'}
    messages.append(receipt)
    replace_candidate(messages, plan, 'terza bozza', 'terza anomalia')
    assert receipt in messages


@pytest.mark.parametrize('prompt', [
    'Ok, ma mi dici quindi il documento cosa mi chiede di fare e cosa non posso fare?',
    "Spiegami il contenuto dell'istanza al cliente.",
    'Cosa dice il documento?',
])
def test_document_followups_do_not_load_unrelated_statutes(prompt):
    from paperagent_server.legal.router import legal_intent
    assert not legal_intent(prompt)


def test_document_question_can_still_request_law():
    from paperagent_server.legal.router import legal_intent
    assert legal_intent("Spiegami il documento e le norme applicabili.")


def test_source_keys_are_resolved_before_validation_and_publication(tmp_path):
    from paperagent_server.casefile.references import resolve_keys
    assert resolve_keys('[S2, pp. 1-3]', {2: 'Ricorso.docx'}) == '[Ricorso.docx, p. 1-3]'
    assert resolve_keys('[S99, p. 1]', {2: 'Ricorso.docx'}) == '[S99, p. 1]'
    assert resolve_keys('[p. 1, p. 3]', {2: 'Ricorso.docx'}) == '[p. 1, p. 3]'
    assert resolve_keys('[S2, p. 1; S2, p. 3]', {2: 'Ricorso.docx'}) == '[Ricorso.docx, p. 1] [Ricorso.docx, p. 3]'


def test_conceptual_quote_is_not_mistaken_for_a_literal_but_attribution_is_checked():
    from paperagent_server.casefile.provenance import literal_quotes
    assert literal_quotes('Lo “splittamento” delle domande è una tesi difensiva.') == []
    assert literal_quotes('Sostiene la necessità dello «splittamento» delle domande.') == []
    assert literal_quotes('Il documento riporta “splittamento”.') == ['splittamento']
    assert literal_quotes('Il documento reca «pagamento già ricevuto».') == ['pagamento già ricevuto']
    # A defined term is the atto's own short name, never a quotation to find in the cited page.
    assert literal_quotes("la signora Laura Rossani (di seguito «la committente») affidava i lavori") == []
    assert literal_quotes("EDILTERNI S.r.l. (d'ora in avanti, «l'impresa»), il contratto (breviter «il contratto»)") == []
    assert literal_quotes("di seguito il decreto, che reca «pagamento già ricevuto».") == ['pagamento già ricevuto']


def test_reading_lane_hides_actions_and_keeps_its_toolset_stable(tmp_path):
    from paperagent_server.tools import READ_TOOLS
    events, log, model = _run(tmp_path, 'Spiegami il contenuto, senza modificare nulla', [
        ('tools', [('whatsapp_send_message', {'contactId': 'x', 'message': 'non richiesto'})]),
        ('text', 'Il documento contiene una richiesta di pagamento.')], DOC)
    assert model.tools[0] == READ_TOOLS == model.tools[1]
    assert not any(e['type'] == 'tool_call' for e in events)
    assert log['refused']['read_only'] == 1


def test_reading_lane_uses_a_smaller_task_specific_prompt(tmp_path):
    from paperagent_server.agent.context import READ_SYSTEM_PROMPT, SYSTEM_PROMPT
    _, _, model = _run(tmp_path, 'Spiegami il contenuto', [('text', 'Richiede il pagamento.')], DOC)
    assert model.requests[0][0]['content'] == READ_SYSTEM_PROMPT
    assert len(READ_SYSTEM_PROMPT) < len(SYSTEM_PROMPT) * .65


def test_whole_document_reference_does_not_invent_a_cited_page():
    from paperagent_server.casefile.provenance import needs_pages
    from paperagent_server.casefile.references import evidence_notation, resolve_keys, source_links
    ids = {'Istanza.docx': 'a' * 64}
    canonical = resolve_keys('La domanda [S2].', {2: 'Istanza.docx'})
    assert canonical == 'La domanda [Istanza.docx].'
    assert needs_pages(canonical)
    rendered = source_links(canonical, ids)
    assert 'document=1' in rendered and 'pagina' not in rendered
    assert evidence_notation(rendered, ids) == canonical


def test_source_keys_in_document_writes_use_the_existing_production_formatter():
    from paperagent_server.agent.dispatch import _fixed
    from paperagent_server.agent.runstate import Plan, RunState
    plan = Plan(session_id='s', history=[], messages=[], prompt_tokens=0, trimmed=[],
                doc_names={2: 'Istanza.docx'})
    args, _, evidence = _fixed(plan, RunState(messages=[]), 'replace_text',
                     {'find': '[S2, p. 1]', 'replace': 'La domanda [S2, p. 1].'})
    assert args['find'] == '[S2, p. 1]'
    assert args['replace'] == 'La domanda (doc. 2).'
    assert evidence['replace'] == 'La domanda [Istanza.docx, p. 1].'


@pytest.mark.parametrize('prompt', ['Invia una email al cliente con la diffida',
                                  'Cerca sul web le ultime sentenze di stamattina'])
def test_missing_executor_is_not_enabled_by_a_classifier_label(prompt):
    from paperagent_server.agent.scope import route_intent
    from paperagent_server.agent.situations import Situation
    assert route_intent('legal', 'available', {'prompt': prompt}).say.situation == Situation.MISSING_OPERATION


@pytest.mark.parametrize('prompt', ['Prepara la diffida e inviala via PEC',
    'Invia la PEC e prepara anche una nota per il cliente', 'Spiegami come inviare una PEC',
    'Non inviare email: voglio solo una spiegazione'])
def test_missing_executor_check_preserves_useful_partial_tasks(prompt):
    from paperagent_server.agent.scope import route_intent
    assert route_intent('legal', 'partial', {'prompt': prompt}).say is None


def test_editor_status_is_not_exposed_as_a_case_fact_in_document_or_tool_context():
    import json

    from paperagent_server.agent.context import compact_document, compact_tool_result
    doc = {'metadata': {'title': 'Istanza', 'status': 'draft'}, 'pages': [
        {'blocks': [{'type': 'paragraph', 'text': 'Testo originale: bozza da verificare.'}]}]}
    compact = compact_document(doc, 10000)
    assert 'status' not in json.loads(compact)['metadata']
    assert 'bozza da verificare' in compact
    assert 'draft' not in compact_tool_result({'ok': True, 'summary': 'Letto', 'data': doc}, 10000)
    assert doc['metadata']['status'] == 'draft'


def test_startup_warms_only_the_admission_prefix_and_accounts_for_its_capacity(tmp_path):
    import asyncio
    from dataclasses import replace

    from test_runs import ScriptedModel, _settings

    from paperagent_server.agent.runs import RunManager
    from paperagent_server.casefile.fascicolo import Store
    from paperagent_server.legal.library import Library
    model = ScriptedModel([])
    settings = replace(_settings(tmp_path, parallel=8), intent_gate_mode='enforce')
    manager = RunManager(settings, model, Library(settings.legal_db), Store(settings.fascicoli_dir))
    calls = []

    async def warm(slot, messages, tools):
        assert manager.scheduler.generating == 1
        calls.append((slot, messages, tools))

    model.warm = warm
    assert asyncio.run(manager.warm_up())
    assert len(calls) == 1 and calls[0][0] == 0 and calls[0][2] == []
    assert calls[0][1][0]['content'] == manager.intent.system
    assert manager.scheduler.generating == 0
