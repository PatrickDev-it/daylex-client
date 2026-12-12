"""Dates, amounts, words and sentences are read one way by every check: the shared readers, and the checks that
used to read them each their own way."""

from datetime import date

from daylex_server.agent.checks import Call, invented
from daylex_server.kit.amounts import amount_after, amounts_in, derivable, has_amount, near_any, show_amount
from daylex_server.kit.dates import DATE, dates_in, has_date, parse_date, show_date
from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
from daylex_server.kit.textmatch import (
    fold,
    paragraphs,
    quote_found,
    quoted_span,
    sentence_spans,
    sentences,
    stems,
    words,
)
from daylex_server.legal import router, terms


def test_a_date_is_read_whichever_way_it_is_written():
    assert dates_in("il 03/09/2026, il 3/9/2026 e il 3 settembre 2026") == {date(2026, 9, 3)}
    assert dates_in("dal 1° marzo 2026") == {date(2026, 3, 1)}
    assert dates_in("il 31/02/2026 non esiste, 12/13/2026 nemmeno") == set()
    assert dates_in("R.G. 123/45/20266") == set()
    assert dates_in('{"as_of": "2020-01-01", "at": "2026-11-27T03:43:27"}') == {date(2020, 1, 1), date(2026, 11, 27)}
    assert dates_in("2020-02-30, 12020-01-01, 2020-01-011") == set()
    # 07-12: a statement of account and a form write 31.03.2024 and 31-03-2024; one sign parts the three figures.
    assert dates_in("il 31.03.2024, il 1-4-2024") == {date(2024, 3, 31), date(2024, 4, 1)}
    assert dates_in("12.05-2024, 1.250.000 euro, 1.2.3") == set()


def test_a_date_is_found_and_written_one_way():
    assert has_date("scadenza il 3 settembre 2026", date(2026, 9, 3))
    assert has_date("scadenza il 03/09/2026", date(2026, 9, 3))
    assert not has_date("scadenza il 13/09/2026", date(2026, 9, 3))
    assert has_date("scadenza il 03.09.2026", date(2026, 9, 3)) and has_date("scadenza il 3-9-2026", date(2026, 9, 3))
    assert not has_date("scadenza il 03/09-2026", date(2026, 9, 3))
    assert has_date('"as_of": "2026-09-03"', date(2026, 9, 3))
    assert not has_date('"as_of": "2026-09-13"', date(2026, 9, 3))
    assert show_date(date(2026, 9, 3)) == "03/09/2026"
    assert parse_date(DATE.search("il 29/02/2028")) == date(2028, 2, 29)


def test_an_amount_is_read_in_cents_whichever_way_it_is_written():
    assert amounts_in("18.450,00 €, € 1.029,60 e 3000 euro") == {1_845_000, 102_960, 300_000}
    assert amounts_in("a claim of EUR 8,200.00") == {820_000}
    assert amounts_in("R.G. 18733/2024, art. 641") == set()
    assert amounts_in("€ 1.029,60. Poi € 5") == {102_960, 500}


def test_an_amount_is_found_and_written_one_way():
    assert has_amount("saldo 1.200 a fine mese", 120_000)
    assert has_amount("saldo 1200,00", 120_000)
    assert has_amount("1.029,60", 102_960)
    assert not has_amount("11.200,00", 120_000)
    assert show_amount(102_960) == "1.029,60 €"
    assert amount_after(r"acconto\D{0,20}?", "compenso 2.000 euro, acconto di € 800") == 80_000
    assert amount_after(r"acconto\D{0,20}?", "nessun acconto") is None
    assert near_any(100_001, {100_000})


def test_the_amounts_a_lawyer_derives_are_not_invented():
    given = {100_000, 40_000}
    values = derivable(given)
    assert {60_000, 140_000, 4_000, 104_000, 126_880} <= values


def test_words_ignore_case_accents_and_punctuation():
    assert words("Credibilita' RAZIONALE.") == ["credibilita", "razionale"]
    assert fold("la credibilità, razionale") == fold("La credibilita' razionale")
    assert quote_found("la credibilita' razionale del teste", "Nella sentenza: la credibilità razionale del teste.")


LASTRICO = ("Il consulente ha accertato che le infiltrazioni provenivano dal lastrico solare, la cui manutenzione "
            "spettava al condominio, e che il danno all'appartamento sottostante si era prodotto nell'inverno del 2016.")


def test_a_quote_copied_with_a_slip_is_found_in_the_texts_own_words():
    """A model copying a passage slips a letter in the middle («solore») or is cut inside the last word: the
    passage is still the one on the page, and what is kept is the page's words, not the copy."""
    slipped = ("le infiltrazioni provenivano dal lastrico solore, la cui manutenzione spettava al condominio, e che il "
               "danno all'appartamento sottostante si era prodo")
    assert not quote_found(slipped, LASTRICO)
    assert quoted_span(slipped, LASTRICO) == (
        "le infiltrazioni provenivano dal lastrico solare, la cui manutenzione spettava al condominio, e che il danno "
        "all'appartamento sottostante si era prodotto")
    assert quoted_span("il danno all'appartamento sottostante si era prodotto", LASTRICO) == (
        "il danno all'appartamento sottostante si era prodotto")


def test_a_slip_that_changes_the_meaning_is_not_the_passage():
    for changed in (
            "le infiltrazioni non provenivano dal lastrico solare, la cui manutenzione spettava al condominio, e che",
            "e che il danno all'appartamento sottostante si era prodotto nell'inverno del 2017",
            "le infiltrazioni provenivano dal tetto, la cui riparazione spettava al condominio, e che il danno",
            "il danno all'appartamento sottostante era prodotto",
            "secondo il consulente il condominio doveva curare il lastrico da cui provenivano le infiltrazioni"):
        assert quoted_span(changed, LASTRICO) is None, changed


def test_a_sentence_does_not_end_at_an_abbreviation_or_a_figure():
    text = "Ai sensi dell'art. 1219 c.c. il debitore è in mora. Deve 800.000 euro; paghi entro il 3/9/2026\nCiao"
    assert sentences(text) == ["Ai sensi dell'art. 1219 c.c. il debitore è in mora.", "Deve 800.000 euro;",
                               "paghi entro il 3/9/2026", "Ciao"]
    assert [text[a:b] for a, b in sentence_spans(text)] == sentences(text)
    for act in ("Il D.Lgs. 10 ottobre 2022, n. 149 ha disposto.", "Visto il d.lgs. 149/2022, si applica."):
        assert sentences(act) == [act]


def test_stems_and_paragraphs():
    assert stems("confisca per equivalente ex art. 19") == ["confisc", "equival"]
    assert stems("somma della confisca", skip=frozenset({"somma", "della"})) == ["confisc"]
    assert paragraphs("uno\n\n  \ndue\ntre") == ["uno", "due\ntre"]


def test_a_day_count_is_fixed_in_place_keeping_the_lines():
    text = "Primo.\nIl 12/03/2026, 25 giorni dopo la consegna del 20/02/2026, ha scritto (art. 5 c.c.).\n\nFine."
    fixed, n = terms.fix_day_counts(text)
    assert n == 1
    assert fixed == text.replace("25 giorni", "20 giorni")


def test_a_term_is_written_with_the_day_it_ends_whatever_the_calendar_moves():
    """task_bench verifica_notifica: the sixtieth day from 14/01/2026 is a Sunday, the block left that end out, and
    the 9B took the end of the forty days written beside it."""
    block = terms.date_intervals("Decreto del 12/01/2026, depositato il 14/01/2026 e notificato il 25/03/2026: il "
                                 "termine di 60 giorni. Ricorso del 10/07/2026, deposito del 20/09/2026.")
    assert ("- dal 12/01/2026 al 25/03/2026: 72 giorni - OLTRE il termine di 60 giorni (scaduto il 13/03/2026, 12 "
            "giorni prima)\n") in block
    assert ("- dal 14/01/2026 al 25/03/2026: 70 giorni - OLTRE il termine di 60 giorni (scaduto il 16/03/2026, primo "
            "giorno non festivo dopo il 15/03/2026, 9 giorni prima)\n") in block
    # Whether August suspends the term is the lawyer's to judge: both ends are written.
    assert ("- dal 10/07/2026 al 20/09/2026: 72 giorni - OLTRE il termine di 60 giorni (scaduto il 08/09/2026, 12 "
            "giorni prima; con la sospensione feriale, il 09/10/2026)") in block
    # The day after a Sunday's end is in time, whatever the count of days says.
    assert "- dal 14/01/2026 al 16/03/2026: 61 giorni - entro il termine di 60 giorni (che scade il 16/03/2026, " in (
        terms.date_intervals("Deposito del 14/01/2026, notifica del 16/03/2026, termine di 60 giorni."))
    ends = terms.shown_deadlines("Il termine di 60 giorni dal 14/01/2026 scadeva il 16/03/2026.", {date(2026, 1, 14)})
    assert {date(2026, 3, 15), date(2026, 3, 16)} <= ends and date(2026, 2, 23) not in ends


def test_a_term_the_request_gives_is_not_measured_on_the_dates_of_the_case():
    """task_bench diffida_fatture: the fifteen days to give the debtor were counted from each invoice's date."""
    invoices = "Fattura del 10/03/2025, scadenza pagamento: 09/04/2025. Fattura del 28/03/2025."
    for request in ("Prepara una diffida per le due fatture, con un termine di 15 giorni.",
                    "Diffida a Gamma Costruzioni perché paghi entro 15 giorni l'importo delle fatture.",
                    "Scrivi la diffida assegnando un termine di 15 giorni dal ricevimento."):
        block = terms.date_intervals(invoices, request)
        assert "- dal 10/03/2025 al 28/03/2025: 18 giorni\n" in block and "termine di 15 giorni" not in block
    # A term the request asks to measure, or one the case's own papers state, is still measured.
    assert "OLTRE il termine di 15 giorni (scaduto il 25/03/2025" in terms.date_intervals(
        invoices, "La contestazione del 28/03/2025 è arrivata entro 15 giorni dalla fattura?")
    assert "OLTRE il termine di 15 giorni (scaduto il 25/03/2025" in terms.date_intervals(
        f"{invoices} Pagamento entro 15 giorni.", "Prepara una diffida con un termine di 10 giorni.")


def test_a_term_counted_backwards_and_a_period_of_months_are_written_with_their_days():
    """task_bench analisi_citazione and parere_recesso (rfc/115): the seventy days before the hearing and the 36 months
    of the contract were left to the 9B, which ended the contract a year early."""
    block = terms.date_intervals("Cita Lambda Legnami a comparire all'udienza del 15/04/2026, invitandola a costituirsi "
                                 "nel termine di settanta giorni prima dell'udienza.\nBergamo, 12/11/2025")
    assert block.endswith("\n- 70 giorni prima del 15/04/2026: il 04/02/2026")
    assert "termine di 70 giorni" not in block  # it does not run onwards from the dates of the case
    assert terms.term_limits("Memoria nel termine di 20 giorni prima dell'udienza; replica entro 10 giorni.") == [10]
    # A Sunday moves the day back, never onwards; August is the lawyer's to judge, so both days are written.
    assert ("- 10 giorni prima del 18/03/2026: il 06/03/2026, ultimo giorno non festivo prima del 08/03/2026"
            ) in terms.date_intervals("Deposito fino a 10 giorni prima del 18/03/2026.")
    assert ("- 20 giorni prima del 10/09/2026: il 21/08/2026; con la sospensione feriale, il 21/07/2026"
            ) in terms.date_intervals("Udienza del 10/09/2026: memorie venti giorni prima.")
    # With two dates in the sentence and none named, the term is nobody's; «giorni liberi» are another count.
    assert "prima del" not in terms.date_intervals("Tra il 10/09/2026 e il 20/09/2026, memorie 20 giorni prima.")
    assert terms.date_intervals("Udienza del 10/09/2026: memorie nel termine di venti giorni liberi prima.") == ""
    contract = terms.date_intervals("Art. 2 - Durata: 36 mesi dal 01/01/2025.\nArt. 3 - Garanzia: sei mesi a decorrere "
                                    "dal 15/08/2025; assistenza per ventiquattro mesi dalla consegna.")
    assert ("- 36 mesi dal 01/01/2025: una durata che comincia quel giorno finisce il 31/12/2027; un termine che "
            "decorre da quel giorno scade il 01/01/2028\n") in contract
    assert "- 6 mesi dal 15/08/2025: una durata che comincia quel giorno finisce il 14/02/2026; " in contract
    assert "24 mesi" not in contract
    # What the papers count from a date is written for any task; the days between their dates only for one on a term.
    services = "Durata: 36 mesi dal 01/01/2025. Disdetta ricevuta il 10/03/2025."
    assert terms.date_intervals(services, between=False).count("\n") == 1
    assert router.calculations("Parere breve sulla possibilità di recedere subito dal contratto.",
                               attachments=services).endswith("un termine che decorre da quel giorno scade il 01/01/2028")
    assert "- dal 01/01/2025 al 10/03/2025: 68 giorni\n" in router.calculations(
        "La disdetta è nei termini?", attachments=services)
    # The count a sentence shows is accepted with those days, and no other.
    ends = terms.shown_deadlines("Il contratto dura 36 mesi dal 01/01/2025, quindi fino al 31/12/2027.",
                                 {date(2025, 1, 1)})
    assert {date(2027, 12, 31), date(2028, 1, 1)} <= ends and date(2026, 12, 31) not in ends
    assert date(2026, 2, 4) in terms.shown_deadlines(
        "Settanta giorni prima dell'udienza del 15/04/2026, cioè entro il 04/02/2026.", {date(2026, 4, 15)})
    assert date(2026, 2, 4) in terms.shown_deadlines(
        "Costituzione nel termine di **70 giorni** prima dell'udienza del **15/04/2026**.", {date(2026, 4, 15)})
    # A day of the block is given to a document that writes it, with no count beside it; any other day is not.
    block = EvidenceSet((Evidence.of(Origin.LEGAL_AUTHORITY, f"art. 1373 c.c.\n\n{contract}\n\nart. 1671 c.c.",
                                     verified=True),))
    assert terms.counted_dates(block.legal_text) >= {date(2027, 12, 31), date(2028, 1, 1), date(2026, 2, 14)}
    assert terms.counted_dates("art. 1373 c.c. in vigore dal 01/01/2028") == set()

    def written(day: str, read: EvidenceSet) -> list[str]:
        call = Call("create_document", {"pages": [{"blocks": [
            {"type": "paragraph", "text": f"Il contratto del 01/01/2025 ha durata di 36 mesi (fino al {day})."}]}]},
            {"ok": True})
        return invented("Parere sul contratto del 01/01/2025.", None, [call], "12/12/2026", read)

    assert written("31/12/2027", block) == [] and written("31/12/2026", block) == ["31/12/2026"]
    assert written("31/12/2027", EvidenceSet()) == ["31/12/2027"]

    # The end of a term a sentence states from a given date, where it writes past that date a day no source gives:
    # the day it miscounted. The start is the given date next after the term, else the last before it. A day the
    # sentence already writes right needs no telling, a date that is not given starts no term, and a day on the
    # other side of the start is not the term's end.
    given = {date(2026, 1, 12), date(2026, 3, 25), date(2026, 4, 15)}
    assert terms.counted_ends("60 giorni dalla pronuncia (12/01/2026) → scadenza **11/03/2026**", given) == [
        "60 giorni dal 12/01/2026 scadono il 13/03/2026"]
    assert terms.counted_ends("Entro 40 giorni dal 12/01/2026, cioè il 20/02/2026.", given) == [
        "40 giorni dal 12/01/2026 scadono il 23/02/2026, primo giorno non festivo dopo il 21/02/2026"]
    assert terms.counted_ends("Costituzione settanta giorni prima dell'udienza del 15/04/2026, cioè il 05/02/2026.",
                              given) == ["70 giorni prima del 15/04/2026 cadono il 04/02/2026"]
    assert terms.counted_ends("La notifica è del 25/03/2026, mentre il termine decorreva dalla pronuncia (12/01/2026) "
                              "e scadeva 60 giorni dopo, il 11/04/2026.", given) == [
        "60 giorni dal 12/01/2026 scadono il 13/03/2026"]
    assert terms.counted_ends("60 giorni dal 12/01/2026 scadono il 13/03/2026.", given) == []
    assert terms.counted_ends("60 giorni dal 14/01/2026 scadono il 11/03/2026.", given) == []
    assert terms.counted_ends("Entro 40 giorni dal 12/01/2026.", given) == []
    assert terms.counted_ends("Notificato il 25/03/2026, oltre il termine di 60 giorni scaduto il 11/03/2026.",
                              given) == []


def test_a_written_date_is_fixed_like_a_numeric_one():
    call = Call("create_document", {"pages": [{"blocks": [{"type": "paragraph", "text": "Notificato il 3 settembre 2026."}]}]},
                {"ok": True})
    assert invented("notificato il 03/09/2026", None, [call], "06/10/2026") == []
    assert "04/09/2026" in " ".join(invented("notificato il 03/09/2026", None,
                                             [Call(call.name, {"pages": [{"blocks": [
                                                 {"type": "paragraph", "text": "Notificato il 4 settembre 2026."}]}]},
                                                 {"ok": True})], "06/10/2026"))
