"""Dates, amounts, words and sentences are read one way by every check: the shared readers, and the checks that
used to read them each their own way."""

from datetime import date

from daylex_server.agent.checks import Call, invented
from daylex_server.kit.amounts import amount_after, amounts_in, derivable, has_amount, near_any, show_amount
from daylex_server.kit.dates import DATE, dates_in, has_date, parse_date, show_date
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
from daylex_server.legal import terms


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


def test_a_written_date_is_fixed_like_a_numeric_one():
    call = Call("create_document", {"pages": [{"blocks": [{"type": "paragraph", "text": "Notificato il 3 settembre 2026."}]}]},
                {"ok": True})
    assert invented("notificato il 03/09/2026", None, [call], "06/10/2026") == []
    assert "04/09/2026" in " ".join(invented("notificato il 03/09/2026", None,
                                             [Call(call.name, {"pages": [{"blocks": [
                                                 {"type": "paragraph", "text": "Notificato il 4 settembre 2026."}]}]},
                                                 {"ok": True})], "06/10/2026"))
