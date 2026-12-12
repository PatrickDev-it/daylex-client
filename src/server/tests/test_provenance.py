"""Regression cases for the boundary between case evidence, legal sources and model inference."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from daylex_server.agent.checks import Call
from daylex_server.agent.context import compact_tool_result
from daylex_server.agent.gates import GateCall, _provenance
from daylex_server.agent.hooks import FollowUp, _precedent_claims, _reply_provenance
from daylex_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session, read_in_sources
from daylex_server.casefile.provenance import ClaimStatus, consultation_evidence, page_evidence, validate_claims
from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
from daylex_server.kit.llm import Completion
from daylex_server.legal import build
from daylex_server.legal.library import Library
from daylex_server.legal.terms import date_intervals


def _sources(case: str = "", legal: str = "") -> EvidenceSet:
    return EvidenceSet(tuple(e for e in (Evidence.of(Origin.CASE_DOCUMENT, case),
                                         Evidence.of(Origin.LEGAL_AUTHORITY, legal, verified=True)) if e.text))


def _statuses(text: str, sources: EvidenceSet, pages: tuple[Evidence, ...] = (),
              library: Library | None = None) -> list[ClaimStatus]:
    return [r.status for r in validate_claims(text, sources, pages, library)]


def test_legal_amount_is_not_evidence_of_a_clients_invoice() -> None:
    sources = _sources(legal="art. 13 D.P.R. 115/2002: contributo unificato euro 518")
    assert _statuses("La fattura non pagata è di 518 €.", sources) == [ClaimStatus.UNSUPPORTED]
    assert _statuses("Il contributo unificato è di 518 €.", sources) == [ClaimStatus.TRACEABLE]


def test_one_sentence_can_contain_a_case_amount_and_a_legal_amount() -> None:
    sources = _sources(case="Fattura insoluta di 8.200 €.", legal="Contributo unificato di 98 €.")
    assert _statuses("La fattura di 8.200 € comporta un contributo unificato di 98 €.", sources) == [
        ClaimStatus.TRACEABLE]
    assert _statuses("La fattura di 518 € comporta un contributo unificato di 98 €.", sources) == [
        ClaimStatus.UNSUPPORTED]
    assert len(validate_claims("La fattura di 8.200 € comporta un contributo unificato di 98 €.", sources)[0]
               .source_ids) == 2


def test_public_grants_and_procedural_dates_are_case_values_not_statutory_tariffs() -> None:
    sources = _sources(case="Contributi pubblici di 19.252.358,18 €. Memoria del 12/02/2024.")
    assert _statuses("I contributi pubblici ammontano a 19.252.358,18 €.", sources) == [ClaimStatus.TRACEABLE]
    assert _statuses("Ha depositato la memoria di costituzione il 12/02/2024.", sources) == [ClaimStatus.TRACEABLE]
    legal_only = _sources(legal="Contributi pubblici di 19.252.358,18 €. Norma del 12/02/2024.")
    assert _statuses("I contributi pubblici ammontano a 19.252.358,18 €.", legal_only) == [ClaimStatus.UNSUPPORTED]
    assert _statuses("Ha depositato la memoria il 12/02/2024.", legal_only) == [ClaimStatus.UNSUPPORTED]


def test_the_total_of_the_amounts_a_reply_lists_is_shown_not_asserted() -> None:
    """task_bench estrazione_fatture (rfc/115): the 9B's table of the three unpaid invoices of five, and under it
    «Totale da pagare: 5.130,00 €», was refused as a value no source holds until the run gave up. The total of the
    case's amounts a reply lists is their sum, cited or not; a total whose operands it does not list is not."""
    statement = ("Fattura 2025/009 euro 2.100,00 PAGATA. Fattura 2025/014 euro 1.220,00 NON PAGATA. Fattura 2025/022 "
                 "euro 3.050,00 NON PAGATA. Fattura 2025/027 euro 975,00 PAGATA. Fattura 2025/031 euro 860,00 NON "
                 "PAGATA.")
    pages, sources = page_evidence([(1, "estratto.txt", 1, statement)]), _sources(case=statement)
    rows = "- 2025/014: 1.220,00 €\n- 2025/022: 3.050,00 €\n- 2025/031: 860,00 €\n\n"

    def total(text: str, amount: str) -> ClaimStatus:
        return next(r.status for r in validate_claims(text, sources, pages) if amount in r.claim)

    for cite in ("", " [estratto.txt, p. 1]"):
        unpaid = "Totale delle fatture non pagate: {} €" + cite + "."
        assert total(rows + unpaid.format("5.130,00"), "5.130") is not ClaimStatus.UNSUPPORTED
        assert total(rows + unpaid.format("5.310,00"), "5.310") is ClaimStatus.UNSUPPORTED
        assert total(unpaid.format("5.130,00"), "5.130") is ClaimStatus.UNSUPPORTED


def test_a_value_cited_to_the_wrong_page_is_refused_with_the_page_that_holds_it() -> None:
    """task_bench verifica_notifica (rfc/115): told only that 25/03/2026 was not on the decree it cited, the 9B cited
    the decree again, twice, until the run gave up."""
    pages = page_evidence([(1, "decreto.txt", 1, "Decreto ingiuntivo. Monza, 12/01/2026."),
                           (2, "relata.txt", 1, "Notificato a mani il giorno 25/03/2026.")])
    [result] = validate_claims("Il decreto del 12/01/2026 è stato notificato il 25/03/2026 [decreto.txt, p. 1].",
                               _sources(), pages)
    assert result.status is ClaimStatus.UNSUPPORTED
    assert result.reason == ("dato non presente nella fonte citata: 25/03/2026 (25/03/2026 è in [relata.txt, p. 1]: "
                             "aggiungi quel riferimento accanto al dato e tieni gli altri)")
    both = "Il decreto del 12/01/2026 [decreto.txt, p. 1] è stato notificato il 25/03/2026 [relata.txt, p. 1]."
    assert [r.status for r in validate_claims(both, _sources(), pages)] == [ClaimStatus.TRACEABLE]
    # The day a term the sentence states ends, counted from a date of the page, is shown arithmetic; a miscount is
    # not: «scadeva il 11/03/2026» was the 9B's, sent back until the run stuck.
    ended = ("Il termine di 60 giorni dal decreto del 12/01/2026 [decreto.txt, p. 1] scadeva il {}, e la notifica è del "
             "25/03/2026 [relata.txt, p. 1].")
    assert [r.status for r in validate_claims(ended.format("13/03/2026"), _sources(), pages)] == [ClaimStatus.TRACEABLE]
    [late] = validate_claims(ended.format("11/03/2026"), _sources(), pages)
    assert late.status is ClaimStatus.UNSUPPORTED and late.reason == (
        "dato non presente nella fonte citata: 11/03/2026 (sul calendario 60 giorni dal 12/01/2026 scadono il "
        "13/03/2026: se la data è la fine di quel termine, scrivi quel giorno)")


def test_a_deadline_one_sentence_counts_holds_where_the_text_names_it_again() -> None:
    """task_bench analisi_e_riassunto (rfc/115): the analysis counted the term once and named its end twice more, each
    refused twice as a date the page does not hold; it ended in part and the lawyer read the note of another task."""
    pages = page_evidence([(1, "atto.txt", 1, "Cita a comparire all'udienza del 15/04/2026.")])
    counted = ("- **Termini**: la convenuta è invitata a costituirsi nel termine di **70 giorni** prima dell'udienza "
               "del 15/04/2026 [atto.txt, p. 1]; il termine scade il **{}** [atto.txt, p. 1].\n"
               "- **Scadenza**: costituzione in giudizio entro il **{}** [atto.txt, p. 1].")
    held = validate_claims(counted.format("04/02/2026", "04/02/2026"), _sources(), pages)
    assert held and all(r.status is not ClaimStatus.UNSUPPORTED for r in held), [(r.claim, r.reason) for r in held]
    # A day no sentence counts is still refused, where it is cited and where it is not.
    wrong = validate_claims(counted.format("04/02/2026", "17/01/2026"), _sources(), pages)
    assert [r.reason for r in wrong if r.status is ClaimStatus.UNSUPPORTED] == [
        "dato non presente nella fonte citata: 17/01/2026"]
    alone = "- **Scadenza**: costituzione in giudizio entro il **04/02/2026** [atto.txt, p. 1]."
    assert [r.status for r in validate_claims(alone, _sources(), pages)] == [ClaimStatus.UNSUPPORTED]
    # Unless the server's own block counted it: what it hands over as counted, it does not send back.
    block = date_intervals("Cita a comparire all'udienza del 15/04/2026, costituendosi settanta giorni prima.")
    assert "il 04/02/2026" in block
    assert all(r.status is not ClaimStatus.UNSUPPORTED for r in validate_claims(alone, _sources(legal=block), pages))


def test_a_miscounted_end_of_a_term_is_told_the_day_the_calendar_gives() -> None:
    """task_bench verifica_notifica (rfc/115): «60 giorni dalla pronuncia (12/01/2026) → scadenza 11/03/2026» went back
    twice with the same day, the verification ended in part and Claude asked it a second time."""
    pages = page_evidence([(1, "decreto.txt", 1, "Monza, 12/01/2026. Depositato in cancelleria il 14/01/2026.")])
    cited = "- Termini: 60 giorni dalla pronuncia (12/01/2026) → scadenza {} [decreto.txt, p. 1]."
    [wrong] = validate_claims(cited.format("11/03/2026"), _sources(), pages)
    assert wrong.status is ClaimStatus.UNSUPPORTED and wrong.reason == (
        "dato non presente nella fonte citata: 11/03/2026 (sul calendario 60 giorni dal 12/01/2026 scadono il "
        "13/03/2026: se la data è la fine di quel termine, scrivi quel giorno)")
    assert ClaimStatus.UNSUPPORTED not in _statuses(cited.format("13/03/2026"), _sources(), pages)
    # Beside a norm too: the day counted from a date of the case is no datum of the norm.
    sources = _sources(case="Monza, 12/01/2026. Notificato il 25/03/2026.",
                       legal="art. 644 c.p.c.: il decreto diventa inefficace qualora la notificazione non sia "
                             "eseguita nel termine di sessanta giorni dalla pronuncia.")
    norm = ("La notifica è avvenuta dopo il termine di 60 giorni dalla pronuncia (12/01/2026 → {}), quindi il decreto "
            "è inefficace ai sensi dell'art. 644 c.p.c.")
    [late] = validate_claims(norm.format("11/03/2026"), sources)
    assert late.status is ClaimStatus.UNSUPPORTED and late.reason.startswith(
        "dato normativo non presente nella fonte: 11/03/2026") and late.reason.endswith(
        "(sul calendario 60 giorni dal 12/01/2026 scadono il 13/03/2026: se la data è la fine di quel termine, "
        "scrivi quel giorno)")
    assert ClaimStatus.UNSUPPORTED not in _statuses(norm.format("13/03/2026"), sources)
    # And in a sentence that names no page, norm or word of the case: it went unread, and the lawyer was told that
    # the decree, served twelve days late, was served in time.
    bare = ("La notifica è stata eseguita il 25/03/2026, mentre il termine per la notificazione decorreva dalla "
            "pronuncia (12/01/2026) e scadeva 60 giorni dopo, il {}.")
    [unread] = validate_claims(bare.format("11/04/2026"), sources)
    assert unread.status is ClaimStatus.UNSUPPORTED and unread.reason == (
        "dato del caso senza riscontro: 11/04/2026 (sul calendario 60 giorni dal 12/01/2026 scadono il 13/03/2026: "
        "se la data è la fine di quel termine, scrivi quel giorno)")
    assert _statuses(bare.format("13/03/2026"), sources) == [ClaimStatus.UNKNOWN]
    assert _statuses("La notifica è stata eseguita il 25/03/2026, oltre 60 giorni dopo la pronuncia.", sources) == [
        ClaimStatus.UNKNOWN]


def test_chat_citation_checks_the_named_page_and_its_exact_values() -> None:
    pages = page_evidence([(1, "fattura.pdf", 1, "Fattura insoluta di 8.200 € del 03/09/2026.")])
    sources = _sources()
    assert _statuses("La fattura è di 8.200 € [fattura.pdf, p. 1].", sources, pages) == [ClaimStatus.TRACEABLE]
    assert _statuses("La fattura è di 9.200 € [fattura.pdf, p. 1].", sources, pages) == [ClaimStatus.UNSUPPORTED]
    assert _statuses("La fattura è di 8.200 € [fattura.pdf, p. 2].", sources, pages) == [ClaimStatus.UNSUPPORTED]
    [quote] = validate_claims("La fattura reca «pagamento già ricevuto» [fattura.pdf, p. 1].", sources, pages)
    # Which words and what to do with them: the 9B wrote an inexact quote again, three times (task_bench, rfc/115).
    assert quote.status is ClaimStatus.UNSUPPORTED and quote.reason == (
        "citazione testuale non trovata nella pagina indicata: «pagamento già ricevuto» non è scritto così; riporta "
        "le parole esatte della pagina oppure togli le virgolette")
    assert [r.status for r in validate_claims("La fattura è di 8.200 € [copia.pdf, p. 1].", sources, pages,
                                              aliases={"copia.pdf": 1})] == [ClaimStatus.TRACEABLE]
    comma_page = page_evidence([(1, "fattura, copia.pdf", 1, "Fattura insoluta di 8.200 €.")])
    assert _statuses("La fattura è di 8.200 € [fattura, copia.pdf, p. 1].", sources, comma_page) == [
        ClaimStatus.TRACEABLE]


def test_a_precedents_amount_cannot_become_the_clients_credit() -> None:
    pages = page_evidence([(1, "precedente.pdf", 1, "Un'altra società vantava 518 €.")],
                          precedents={1: "Cass. 100/2020"})
    assert pages[0].origin == Origin.PRECEDENT
    assert _statuses("Il credito del cliente è di 518 €.", _sources(), pages) == [ClaimStatus.UNSUPPORTED]


def test_precedent_text_remains_available_to_legacy_citation_audit_but_not_case_checks() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                prompt="Valuta il credito.", evidence="Fattura 8.200 €. Precedente: 518 €.",
                case_evidence="Fattura 8.200 €.", precedents={2: "Cass. 100/2020"})
    assert "518" in plan.known
    assert "518" not in read_in_sources(plan, RunState(messages=[])).case_text


def test_legal_dates_and_identifiers_do_not_become_case_details() -> None:
    sources = _sources(legal="Norma del 09/10/2002; P.IVA 12345678901")
    assert _statuses("La fattura è stata notificata il 09/10/2002.", sources) == [ClaimStatus.UNSUPPORTED]
    assert _statuses("La controparte ha P.IVA 12345678901.", sources) == [ClaimStatus.UNSUPPORTED]


def test_consulted_pages_keep_their_own_origin_and_stable_ids() -> None:
    content = "[fattura.pdf, p. 1]\nCredito di 8.200 €.\n\n[precedente.pdf, p. 2]\nAltro credito di 518 €."
    names = {1: "fattura.pdf", 2: "precedente.pdf"}
    found = consultation_evidence(content, names, frozenset(), {2: "Cass. 100/2020"},
                                  attachment=True)
    assert [e.origin for e in found] == [Origin.CASE_DOCUMENT, Origin.PRECEDENT]
    assert [e.source_id for e in found] == [e.source_id for e in consultation_evidence(
        content, names, frozenset(), {2: "Cass. 100/2020"}, attachment=True)]
    assert found[0].version == found[0].source_id.rsplit(":", 1)[-1]
    assert found[0].version != Evidence.of(Origin.CASE_DOCUMENT, "Un altro testo", document=1, page=1).version
    assert Evidence.of(Origin.LEGAL_AUTHORITY, "art. 13 | testo vigente al 02/11/2026").effective_on == "02/11/2026"
    wire = compact_tool_result({"ok": True, "summary": content}, 2000)
    assert [e.origin for e in consultation_evidence(wire, names, frozenset(),
                                                    {2: "Cass. 100/2020"}, attachment=True)] == [
        Origin.CASE_DOCUMENT, Origin.PRECEDENT]


def test_semantic_paraphrase_is_unknown_not_falsely_certified() -> None:
    assert _statuses("La condotta integra un grave inadempimento.", _sources(case="Contratto e solleciti.")) == [
        ClaimStatus.UNKNOWN]


@pytest.fixture
def library(tmp_path: Path) -> Library:
    path = tmp_path / "legal.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript(build.SCHEMA)
        act = db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source) "
                         "VALUES('D.P.R. 115/2002', 'Spese di giustizia', 'urn', 'D.P.R.', '115', 2002, 1, 'normattiva-api')").lastrowid
        db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, '13', 'Art. 13', "
                   "'Importi', 'Il contributo unificato è di euro 98')", (act,))
    return Library(path)


def test_a_legal_amount_must_match_the_article_it_cites(library: Library) -> None:
    sources = _sources(legal="art. 13 D.P.R. 115/2002: euro 98")
    assert _statuses("L'art. 13 D.P.R. 115/2002 prevede 98 €.", sources, library=library) == [
        ClaimStatus.TRACEABLE]
    assert _statuses("L'art. 13 D.P.R. 115/2002 prevede 518 €.", sources, library=library) == [
        ClaimStatus.UNSUPPORTED]
    assert _statuses("L'art. 13 D.P.R. 115/2002 stabilisce «euro 518».", sources, library=library) == [
        ClaimStatus.UNSUPPORTED]


def test_the_same_validator_is_used_for_draft_calls_and_final_replies() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                prompt="Valuta la fattura.", sources="art. 13 D.P.R. 115/2002: euro 518",
                doc_names={1: "fattura.pdf"})
    state = RunState(messages=[])
    reads = []

    def pages(session: str) -> list[tuple[int, str, int, str]]:
        reads.append(session)
        return [(1, "fattura.pdf", 1, "Fattura insoluta di 8.200 €.")]

    store = SimpleNamespace(cited_pages=lambda session, text: pages(session))
    args = {"page": 1, "position": 1, "block": {"type": "paragraph", "text": "La fattura è di 518 € (doc. 1)."}}
    gate = GateCall(plan, state, "insert_block", args, [], None, store)  # type: ignore[arg-type]
    assert asyncio.run(_provenance(gate)) is not None

    run = Run(plan, state, RunMetrics(), Session("s"))
    phases = SimpleNamespace(store=store, library=None)

    async def check(text: str) -> list[FollowUp]:
        return [e async for e in _reply_provenance(
            phases, run, Completion(text=text))]

    assert len(asyncio.run(check("La fattura è di 518 € [fattura.pdf, p. 1]."))) == 1
    assert asyncio.run(check("La fattura è di 8.200 € [fattura.pdf, p. 1].")) == []
    assert asyncio.run(check("Si può sostenere una diversa qualificazione giuridica.")) == []
    assert len(asyncio.run(check("(Riferimenti: art. 641 c.p.c., FONTI VERIFICATE.)"))) == 1
    meta = GateCall(plan, state, "insert_block", {"block": {"type": "paragraph", "text": "Fonte: RAG"}},
                    [], None, store)  # type: ignore[arg-type]
    assert asyncio.run(_provenance(meta)) is not None
    assert reads == ["s", "s", "s"]
    assert read_in_sources(plan, state).legal_text.endswith("euro 518")


def test_the_norms_check_reads_the_private_candidate_before_publication() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                precedents={1: "Cass. n. 1/2020"}, critique="Rivedi la memoria")
    state = RunState(messages=[])
    state.calls.append(Call("create_document", {"title": "Memoria", "pages": [
        {"title": "Fatti", "blocks": [{"type": "paragraph", "text": "Testo verificato."}]}]}, {"ok": True}))
    run = Run(plan, state, RunMetrics(), Session("s"))
    captured = []

    async def explain(run, reply, calls):
        captured.append(reply)
        if False:
            yield {}

    async def check_support(run):
        if False:
            yield {}

    async def check():
        phases = SimpleNamespace(explain=explain, check_support=check_support)
        assert [e async for e in _precedent_claims(phases, run, Completion(text="Risposta candidata."))] == []
        await state.norms_job

    asyncio.run(check())
    assert state.reply == [] and captured == ["Risposta candidata."]


def test_the_lawyers_own_words_quoted_beside_an_article_are_not_a_quote_of_it(library: Library) -> None:
    said = Evidence.of(Origin.REQUEST, "redigi la memoria\nla nostra linea: intenzione ma non dolo")
    sources = EvidenceSet((said, Evidence.of(Origin.LEGAL_AUTHORITY, "art. 13 D.P.R. 115/2002: euro 98",
                                             verified=True)))
    text = "La tesi «intenzione ma non dolo» non trova corrispettivo nell'art. 13 D.P.R. 115/2002."
    assert ClaimStatus.UNSUPPORTED not in _statuses(text, sources, library=library)
    assert _statuses("L'art. 13 D.P.R. 115/2002 stabilisce «euro 518».", sources, library=library) == [
        ClaimStatus.UNSUPPORTED]


def test_the_open_documents_words_quoted_by_a_sentence_citing_no_norm_are_not_a_quote_of_it(library: Library) -> None:
    """ti-lean-train 01-12, appunti: the notes marked as asked, the reply said the reference «(art. 1218 c.c.)» stays
    unmarked, and quoted the block as it now reads; both went back as words art. 1218 c.c. does not hold, until the
    run stuck (58 refusals, 18 runs). A sentence that cites the norm itself still has its quote checked against it."""
    kept = ("Il testimone colloca l'urto sul lato destro. (appunto: richiamare il perito) "
            "Si richiama la regola generale (art. 13 D.P.R. 115/2002).")
    sources = EvidenceSet((Evidence.of(Origin.OPEN_DOCUMENT, kept),
                           Evidence.of(Origin.LEGAL_AUTHORITY, "art. 13 D.P.R. 115/2002: euro 98", verified=True)))
    for reply in ("Il riferimento «(art. 13 D.P.R. 115/2002)» è un riferimento normativo: resta senza segni.",
                  "Il secondo paragrafo ora è «Il testimone colloca l'urto sul lato destro. "
                  "(==__appunto: richiamare il perito__==) Si richiama la regola generale (art. 13 D.P.R. 115/2002).»"):
        assert ClaimStatus.UNSUPPORTED not in _statuses(reply, sources, library=library), reply
    # ti-lean-train31: the note marked, and the reference named beside it is no source of the quote
    named = ("L'appunto è ora «(==__appunto: richiamare il perito__==)», mentre il riferimento "
             "(art. 13 D.P.R. 115/2002) resta senza segni.")
    assert ClaimStatus.UNSUPPORTED not in _statuses(named, sources, library=library)
    assert _statuses("L'art. 13 D.P.R. 115/2002 stabilisce «si richiama la regola generale».", sources,
                     library=library) == [ClaimStatus.UNSUPPORTED]


def test_a_quote_across_a_change_the_run_made_is_of_the_document_as_the_run_left_it(library: Library) -> None:
    """ti-lean-train31 01-12, articolo: the run turned «lo storno» of art. 15 into «l'addebito», and the reply quoting
    the article as it now reads went back twice as words no norm holds: the quote runs across the change, so neither
    the document as opened nor the sentence the call wrote holds it. A sentence citing a norm still has its quote
    checked against the norm."""
    block = "L'estratto conto riporta lo storno della commissione contestata. Per il subappalto il termine è di 52 giorni."
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt="Correggi l'art. 15.",
                sources="art. 13 D.P.R. 115/2002: euro 98",
                document={"title": "Contratto", "pages": [{"title": "Clausole", "blocks": [
                    {"type": "heading", "text": "Art. 15 – Subappalto"}, {"type": "paragraph", "text": block}]}]})
    state = RunState(messages=[])
    state.calls.append(Call("replace_text", {"find": "L'estratto conto riporta lo storno della commissione contestata.",
                                             "replace": "L'estratto conto riporta l'addebito della commissione contestata."},
                            {"ok": True}))
    run = Run(plan, state, RunMetrics(), Session("s"))
    phases = SimpleNamespace(store=SimpleNamespace(), library=library)

    async def check(text: str) -> list[FollowUp]:
        return [e async for e in _reply_provenance(phases, run, Completion(text=text))]

    assert asyncio.run(check("L'art. 15 ora recita «L'estratto conto riporta l'addebito della commissione contestata. "
                             "Per il subappalto il termine è di 52 giorni.».")) == []
    assert len(asyncio.run(check("L'art. 13 D.P.R. 115/2002 stabilisce «per il subappalto il termine è di 52 giorni»."))) == 1


def test_a_quote_that_is_only_a_reference_names_the_norm_and_quotes_none_of_its_words(library: Library) -> None:
    """ti-lean-train31 01-12, appunti: «il secondo paragrafo cita «(art. 1218 c.c.)» a proposito di una notifica di
    violazione dei dati — la fonte rilevante è l'art. 33 GDPR» went back as words art. 1218 c.c. does not hold. A quote
    that is nothing but a reference names its norm; one with words of its own is still checked against it."""
    sources = EvidenceSet((Evidence.of(Origin.LEGAL_AUTHORITY, "art. 13 D.P.R. 115/2002: euro 98", verified=True),))
    named = "Il paragrafo cita «(art. 13 D.P.R. 115/2002)» per la notifica: la fonte rilevante è l'art. 13 D.P.R. 115/2002."
    assert ClaimStatus.UNSUPPORTED not in _statuses(named, sources, library=library)
    worded = "Il paragrafo cita «art. 13 D.P.R. 115/2002, euro 518» per la notifica: la fonte è l'art. 13 D.P.R. 115/2002."
    assert _statuses(worded, sources, library=library) == [ClaimStatus.UNSUPPORTED]


def test_the_title_of_a_document_of_the_run_quoted_in_the_reply_names_it(library: Library) -> None:
    """q8 fix9 lavoro-temporal_gap: «Documentazione creata: «Nota operativa di verifica tecnica - Art. 183 c.p.c.»
    (1 pagina).» went back twice as a quote of art. 183 c.p.c. the norm does not hold, and the 9B took back its
    right reply. A title the run gave a document, or the open document's, is the document's name."""
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt="Crea la nota.",
                sources="art. 13 D.P.R. 115/2002: euro 98",
                document={"title": "Parere sulle spese - art. 13 D.P.R. 115/2002", "pages": []})
    state = RunState(messages=[])
    state.calls.append(Call("create_document", {"title": "Nota sul contributo - art. 13 D.P.R. 115/2002", "pages": [
        {"title": "Importi", "blocks": [{"type": "paragraph", "text": "Il contributo unificato è di euro 98."}]}]},
        {"ok": True}))
    run = Run(plan, state, RunMetrics(), Session("s"))
    phases = SimpleNamespace(store=SimpleNamespace(), library=library)

    async def check(text: str) -> list[FollowUp]:
        return [e async for e in _reply_provenance(phases, run, Completion(text=text))]

    assert asyncio.run(check("Documentazione creata: «Nota sul contributo - art. 13 D.P.R. 115/2002» (1 pagina).")) == []
    assert asyncio.run(check("Ho aggiornato «Parere sulle spese - art. 13 D.P.R. 115/2002».")) == []
    assert len(asyncio.run(check("L'art. 13 D.P.R. 115/2002 stabilisce «il contributo è dovuto in misura doppia»."))) == 1


def test_what_the_lawyer_wrote_earlier_in_the_chat_is_the_request_evidence() -> None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt="ok, fammi l'atto",
                conversation="la notifica è del 3 marzo 2025\nok, fammi l'atto")
    request = read_in_sources(plan, RunState(messages=[])).text(Origin.REQUEST)
    assert "3 marzo 2025" in request and "fammi l'atto" in request


def test_a_document_reference_the_open_document_already_makes_is_kept_not_cited_anew() -> None:
    """q8_hard appunti: the 9B rewrote a block to mark the note after it, and the sentence before the note, the open
    document's own, was refused for «(doc. 4)» until the run failed. A new sentence citing doc. 4 still is."""
    kept = "La controparte ha depositato la memoria (doc. 4) entro il termine. (appunto: sentire il cliente)"
    sources = EvidenceSet((Evidence.of(Origin.OPEN_DOCUMENT, kept),))
    assert _statuses("La controparte ha depositato la memoria (doc. 4) entro il termine.", sources) != [
        ClaimStatus.UNSUPPORTED]
    [made] = validate_claims("La controparte ha rinunciato alla domanda (doc. 4).", sources)
    assert made.reason == "doc. 4 non presente tra gli allegati producibili"


def test_a_sentence_naming_the_open_documents_references_cites_no_attachment() -> None:
    """ti-lean-train31 01-12: "i riferimenti a norme e documenti (art. 1218 c.c., doc. 4) restano senza segni" went
    back 90 times as a citation of an attachment doc. 4 (the Qwen teacher 19, the 9B writer on dev 9): the reply named
    the references the note keeps unmarked. A reference the open document does not write is still refused."""
    kept = "La controparte ha depositato la memoria (doc. 4) entro il termine. (appunto: sentire il cliente)"
    sources = EvidenceSet((Evidence.of(Origin.OPEN_DOCUMENT, kept),))
    for reply in ("I riferimenti a norme e documenti (art. 1218 c.c., doc. 4) restano senza segni, come richiesto.",
                  "Il richiamo «doc. 4» del terzo paragrafo resta come scritto."):
        assert ClaimStatus.UNSUPPORTED not in _statuses(reply, sources), reply
    [other] = validate_claims("Il riferimento (doc. 5) resta senza segni.", sources)
    assert other.reason == "doc. 5 non presente tra gli allegati producibili"


def test_a_reference_that_names_no_document_says_so_and_how_a_norm_is_cited() -> None:
    """q8 fix5: with nothing attached the 9B cited art. 641 c.p.c. as [S1, p. 1]; told "page not found" five times,
    it kept the key and changed the page. A reference to no document is not a wrong page."""
    sources = _sources(legal="Art. 641 c.p.c.: decreto motivato entro trenta giorni dal deposito del ricorso.")
    [unknown] = validate_claims("L'art. 641 c.p.c. [S1, p. 1] prevede il decreto entro trenta giorni.", sources)
    assert unknown.status == ClaimStatus.UNSUPPORTED
    assert "nessun documento" in unknown.reason and "articolo" in unknown.reason
    pages = page_evidence([(1, "fattura.pdf", 1, "Fattura insoluta di 8.200 €.")])
    [wrong_page] = validate_claims("La fattura è di 8.200 € [S1, p. 2].", sources, pages, aliases={"S1": 1})
    assert wrong_page.reason.startswith("pagina [S1, p. 2] non trovata: p. N è la pagina del documento")
    # task_bench domanda_contratto_lungo: the contract's art. 17 cited as «p. 17», a page it does not have, loads no
    # page to check; it is still a document of the request, at a wrong page.
    [no_page] = validate_claims("La penale è dello 0,3% [contratto.txt, p. 17].", sources, (),
                                aliases={"contratto.txt": 1})
    assert no_page.reason.startswith("pagina [contratto.txt, p. 17] non trovata")
