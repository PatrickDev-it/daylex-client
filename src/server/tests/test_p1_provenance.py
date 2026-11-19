"""P1 evidence policy: preserve legal inference and expose only demonstrable source conflicts."""

from __future__ import annotations

import asyncio

from paperagent_server.agent.dispatch import _fixed
from paperagent_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from paperagent_server.agent.semantic_audit import observe, sample
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.casefile.provenance import (
    ClaimStatus,
    consultation_evidence,
    page_evidence,
    source_conflicts,
    validate_claims,
)
from paperagent_server.casefile.references import meta_source_note
from paperagent_server.kit.evidence import Evidence, EvidenceSet, Origin
from paperagent_server.legal.router import legal_intent


def test_a_value_inside_a_statutory_bracket_is_not_hard_rejected() -> None:
    sources = EvidenceSet((Evidence.of(
        Origin.LEGAL_AUTHORITY,
        "Il contributo è euro 518 per i processi di valore superiore a euro 26.000 e fino a euro 52.000.",
        verified=True),))
    inside = validate_claims("Per un valore di 40.000 € il contributo è 518 €.", sources)
    outside = validate_claims("Per un valore di 70.000 € il contributo è 518 €.", sources)
    assert [r.status for r in inside] == [ClaimStatus.UNKNOWN]
    assert [r.status for r in outside] == [ClaimStatus.UNKNOWN]


def test_an_ocr_page_discrepancy_needs_review_not_a_hard_refusal() -> None:
    pages = page_evidence([(1, "scansione.pdf", 1, "La fattura indica 8.200 €.")], ocr=frozenset({1}))
    assert pages[0].uncertain
    results = validate_claims("La fattura è di 8.300 € [scansione.pdf, p. 1].", EvidenceSet(), pages)
    assert [r.status for r in results] == [ClaimStatus.UNKNOWN]


def test_explicit_conflicting_documents_keep_both_attributions() -> None:
    pages = page_evidence([
        (1, "quietanza.pdf", 1, "La fattura n. 17/2026 è saldata."),
        (2, "estratto.pdf", 1, "La fattura n. 17/2026 non è saldata."),
    ])
    found = source_conflicts(pages)
    assert len(found) == 1
    assert {e.name for e in found[0].sources} == {"quietanza.pdf", "estratto.pdf"}
    assert not source_conflicts(page_evidence([
        (1, "prima.pdf", 1, "La fattura n. 17/2026 è saldata."),
        (2, "seconda.pdf", 1, "La fattura n. 18/2026 non è saldata."),
    ]))


def test_an_explicit_amount_conflict_is_detected_without_promoting_a_precedent() -> None:
    pages = page_evidence([
        (1, "fattura.pdf", 1, "La fattura n. 17/2026 è di 8.200 €."),
        (2, "copia.pdf", 1, "La fattura n. 17/2026 è di 8.300 €."),
        (3, "precedente.pdf", 1, "La fattura n. 17/2026 è di 518 €."),
    ], precedents={3: "Cass. n. 1/2020"})
    found = source_conflicts(pages)
    assert len(found) == 1
    assert {e.name for e in found[0].sources} == {"fattura.pdf", "copia.pdf"}


def test_a_conflict_in_ocr_text_is_advisory_and_marks_uncertainty() -> None:
    pages = page_evidence([
        (1, "scansione.pdf", 1, "La fattura n. 17/2026 è saldata."),
        (2, "estratto.pdf", 1, "La fattura n. 17/2026 non è saldata."),
    ], ocr=frozenset({1}))
    found = source_conflicts(pages)
    assert len(found) == 1
    assert "OCR da verificare" in found[0].note()


def test_internal_retrieval_labels_are_not_public_citations() -> None:
    assert meta_source_note("(Riferimenti: art. 641 c.p.c., FONTI VERIFICATE.)")
    assert meta_source_note("Fonte: RAG")
    assert meta_source_note("Secondo il RAG, l'articolo è vigente.")
    assert meta_source_note("Il sistema RAG serve solo a recuperare i documenti.") is None


def test_semantic_shadow_is_bounded_observational_and_logs_no_text() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                prompt="L'importo indicato dal cliente è 8.200 €.",
                evidence="[fattura.pdf, p. 1]\nLa fattura è di 8.200 €.",
                passages="[fattura.pdf, p. 1]\nLa fattura è di 8.200 €.")
    run = Run(plan, RunState(messages=[]), RunMetrics(), Session("s"))

    class Scheduler:
        async def structured(self, *args: object, **kwargs: object):
            assert kwargs["sampling"] == {"temperature": 0, "top_p": 1}
            yield {"type": "json", "data": {"results": [
                {"index": 0, "label": "entailed", "evidence": [{"source_id": "s1", "quote": "La fattura è di 8.200 €"}]}]}}

    reply = "La fattura è di 8.200 € [fattura.pdf, p. 1]."
    claims, sources = sample(reply, run)
    assert len(claims) == 1 and "fattura.pdf" in sources["s1"] and plan.prompt == sources['s0']

    async def check() -> list[dict]:
        return [event async for event in observe(Scheduler(), run, reply)]  # type: ignore[arg-type]

    assert asyncio.run(check()) == []
    assert run.metrics.semantic_audit is not None
    assert run.metrics.semantic_audit["entailed"] == 1
    assert "fattura" not in str(run.metrics.entry(run.state))


def test_create_document_drops_only_trailing_blank_pages() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[])
    page = {"title": "Nota", "blocks": [{"type": "paragraph", "text": "Testo utile."}]}
    empty = {"title": "", "blocks": [{"type": "paragraph", "text": "  "}]}
    args = {"title": "Nota", "pages": [page, empty]}
    fixed, notes, _ = _fixed(plan, RunState(messages=[]), "create_document", args)
    assert len(fixed["pages"]) == 1
    assert "pagina finale vuota rimossa" in notes
    preserved, _, _ = _fixed(plan, RunState(messages=[]), "create_document",
                          {"title": "Nota", "pages": [empty, page]})
    assert len(preserved["pages"]) == 2


def test_real_case_file_passages_reach_the_conflict_detector(tmp_path) -> None:
    store = Store(str(tmp_path))
    store.add("s", "quietanza.txt", "text/plain", "La fattura n. 17/2026 è saldata.".encode(), added=1)
    store.add("s", "estratto.txt", "text/plain", "La fattura n. 17/2026 non è saldata.".encode(), added=2)
    _, passages = store.context("s", "La fattura 17/2026 è saldata?", {"quietanza.txt", "estratto.txt"})
    names = {card["index"]: card["name"] for card in store.cards("s")}
    found = source_conflicts(consultation_evidence(passages, names, frozenset(), {}, attachment=True))
    assert len(found) == 1
    assert "doc. 1" in found[0].note() and "doc. 2" in found[0].note()


def test_document_lookup_does_not_trigger_a_topical_law_search() -> None:
    assert not legal_intent("Cosa dice la perizia sui pagamenti?")
    assert legal_intent("Cosa dice l'articolo 1219 c.c.?")
    assert legal_intent("Cosa dice la perizia sui pagamenti?", parere=True)
