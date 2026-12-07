"""rfc/044: a draft goes through when its values are the case's. The whole case file answers for a value the run's
passages do not hold, a case figure stays the case's in a sentence that cites the law, a page is found by its
production number, and a value sent back twice becomes its placeholder at the server instead of one more rewrite."""

from __future__ import annotations

from daylex_server.agent.checks import Call, invented, review_call
from daylex_server.agent.dispatch import _fixed
from daylex_server.agent.runstate import Plan, RunState
from daylex_server.casefile.provenance import (
    CaseFile,
    ClaimStatus,
    page_evidence,
    production_number,
    validate_claims,
)
from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin

TODAY = "13/11/2026"
PAGES = [(1, "contratto.pdf", 1, "Il corrispettivo pattuito è di € 48.500,00."),
         (1, "contratto.pdf", 2, "Consegna dei lavori il 15 marzo 2025."),
         (2, "sentenza_altro_giudizio.pdf", 1, "Condanna al pagamento di € 12.345,00 entro il 4 aprile 2024.")]


def _case_file(reads: list[str] | None = None) -> CaseFile:
    def pages(session: str) -> list[tuple[int, str, int, str]]:
        if reads is not None:
            reads.append(session)
        return PAGES
    return CaseFile(pages, "s", precedents={2})


def _call(text: str) -> Call:
    return Call("create_document", {"title": "Atto", "pages": [{"blocks": [{"type": "paragraph", "text": text}]}]},
                {"ok": True})


def _statuses(results: list) -> list[ClaimStatus]:
    return [r.status for r in results]


def test_the_whole_case_file_answers_for_a_value_the_passages_do_not_hold() -> None:
    text = "Il corrispettivo pattuito è di € 48.500,00."
    assert invented("Redigi l'atto.", None, [_call(text)], TODAY) != []
    assert invented("Redigi l'atto.", None, [_call(text)], TODAY, case_file=_case_file()) == []
    assert ClaimStatus.UNSUPPORTED not in _statuses(validate_claims(text, EvidenceSet(), case_file=_case_file()))


def test_a_value_nobody_gave_is_still_refused() -> None:
    text = "La penale applicata è di € 7.777,00."
    assert len(invented("Redigi l'atto.", None, [_call(text)], TODAY, case_file=_case_file())) == 1


def test_a_figure_of_another_trial_is_never_a_fact_of_this_case() -> None:
    text = "Il convenuto deve € 12.345,00."
    assert len(invented("Redigi l'atto.", None, [_call(text)], TODAY, case_file=_case_file())) == 1


def test_a_case_figure_stays_the_case_s_in_a_sentence_that_cites_the_law() -> None:
    read = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, "Email del 2 settembre 2025: denuncia dei vizi. "
                                                          "Penale pattuita: € 3.200,00."),))
    for text in ("Il termine di decadenza previsto dalla norma decorre dal 2 settembre 2025.",
                 "La legge fissa la penale in € 3.200,00."):
        assert invented("", None, [_call(text)], TODAY, read) == []
        assert ClaimStatus.UNSUPPORTED not in _statuses(validate_claims(text, read))
    law = EvidenceSet((Evidence.of(Origin.LEGAL_AUTHORITY, "La sanzione è di € 5.000,00.", verified=True),))
    assert invented("", None, [_call("Il debitore ha versato € 5.000,00 al creditore.")], TODAY, law) != []


def test_a_page_cited_by_its_production_number_is_the_page_of_that_document() -> None:
    assert production_number("doc. 1") == 1 and production_number("contratto.pdf") is None
    pages = page_evidence(PAGES[:2])
    right = validate_claims("I lavori sono stati consegnati il 15 marzo 2025 [doc. 1, p. 2].", EvidenceSet(), pages)
    wrong = validate_claims("I lavori sono stati consegnati il 16 marzo 2025 [doc. 1, p. 2].", EvidenceSet(), pages)
    assert ClaimStatus.UNSUPPORTED not in _statuses(right)
    assert ClaimStatus.UNSUPPORTED in _statuses(wrong)


def test_the_case_file_is_read_once_and_only_when_a_value_is_missing() -> None:
    reads: list[str] = []
    case_file = _case_file(reads)
    read = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, "Il corrispettivo pattuito è di € 48.500,00."),))
    assert invented("", None, [_call("Corrispettivo di € 48.500,00.")], TODAY, read, case_file) == []
    assert reads == []
    for _ in range(2):
        assert invented("", None, [_call("Lavori consegnati il 15 marzo 2025.")], TODAY, read, case_file) == []
    assert reads == ["s"]


def test_a_value_sent_back_twice_becomes_its_placeholder_at_the_server() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt="Redigi l'atto.",
                today=TODAY, doc_names={1: "contratto.pdf"})
    state = RunState(messages=[])
    state.case_file = _case_file()
    args = _call("La penale applicata è di € 7.777,00, oltre al corrispettivo di € 48.500,00.").args
    first, notes, _ = _fixed(plan, state, "create_document", args)
    assert first == args and notes == []
    assert review_call(plan.prompt, None, [], "create_document", first, TODAY, "", case_file=state.case_file,
                       unfounded=state.unfounded)
    assert len(state.unfounded) == 1
    again, notes, _ = _fixed(plan, state, "create_document", args)
    text = again["pages"][0]["blocks"][0]["text"]
    assert "7.777" not in text and "[importo]" in text and "48.500,00" in text and len(notes) == 1
    assert review_call(plan.prompt, None, [], "create_document", again, TODAY, "", case_file=state.case_file) is None


MEMO = " ".join(["La difesa sostiene che l'imputato, al momento del fatto, versava in uno stato di vizio parziale di mente "
                 "documentato dalla perizia e dal ricovero precedente."] * 12)


def _in_writing(request: str, text: str, calls: list[Call] | None = None) -> list:
    import asyncio
    from types import SimpleNamespace

    from daylex_server.agent.hooks import _in_writing as hook
    from daylex_server.agent.runstate import Run, RunMetrics, Session
    from daylex_server.kit.llm import Completion

    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], request=request)
    state = RunState(messages=[], calls=calls or [])
    run = Run(plan, state, RunMetrics(), Session("s"))

    async def check() -> list:
        return [e async for e in hook(SimpleNamespace(), run, Completion(text=text))]
    return asyncio.run(check())


def test_the_work_asked_in_writing_goes_in_the_document_not_the_chat() -> None:
    from daylex_server.agent.intents import asks_in_writing
    for request in ("fammi l'atto", "ok procedi con quello che ti ho detto", "scrivila tu da capo",
                    "mettilo in un documento", "scrivimela", "redigi l'atto di citazione"):
        assert asks_in_writing(request), request
    for request in ("cosa dice la documentazione", "cosa dice l'elaborato peritale", "mi scrivi l'atto?",
                    "riassumimi in tre righe la perizia", "entro quando va notificata l'opposizione?", "ok vai"):
        assert not asks_in_writing(request), request
    assert len(_in_writing("fammi l'atto", MEMO)) == 1
    assert _in_writing("fammi l'atto", "Prima di scriverlo mi serve la data della notifica.") == []
    assert _in_writing("cosa dice la documentazione", MEMO) == []
    assert _in_writing("fammi l'atto", MEMO, [_call("Atto.")]) == []


def test_the_version_of_a_norm_is_never_a_date_the_case_must_give() -> None:
    """q8 fix5: the 9B copied "versione indicizzata al 05/03/2026" from the head of the article the server served, and
    the date was refused as made up; whether it is the verified version is provenance's check, not this one's."""
    for head in ("versione indicizzata al 05/03/2026", "vigenza 05/03/2026", "versione al 2026-03-05"):
        assert invented("Redigi l'atto.", None, [_call(f"Art. 641 c.p.c. ({head}): il giudice provvede.")], TODAY) == []
    assert invented("Redigi l'atto.", None, [_call("Il 05/03/2026 il cliente ha pagato.")], TODAY) == ["05/03/2026"]


def test_an_amount_a_table_writes_without_its_currency_is_the_cases() -> None:
    # 07-12 fidelity bench: a statement of account writes "8.438,20" under a column headed "Importo €"; the draft
    # that cites "€ 8.438,20" quotes it, and a whole number of the same digits (an article, a docket) never counts.
    read = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, "Data | Descrizione | Importo €\n"
                                                          "14/03/2024 | Bonifico | 8.438,20\nart. 2770 c.c."),))
    text = "Il bonifico del 14 marzo 2024 è di € 8.438,20."
    assert invented("", None, [_call(text)], TODAY, read) == []
    assert ClaimStatus.UNSUPPORTED not in _statuses(validate_claims(text, read))
    pages = [(1, "estratto.pdf", 1, "14/03/2024 | Bonifico | 8.438,20")]
    held = CaseFile(lambda session: pages, "s")
    assert invented("", None, [_call(text)], TODAY, case_file=held) == []
    assert invented("", None, [_call("La penale è di € 2.770,00.")], TODAY, read) == ["2.770,00 €"]
