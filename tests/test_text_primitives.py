"""Dates, amounts, words and sentences are read one way by every check: the shared readers, and the checks that
used to read them each their own way."""

from datetime import date

from paperagent_server.agent.checks import Call, invented
from paperagent_server.kit.amounts import amount_after, amounts_in, derivable, has_amount, near_any, show_amount
from paperagent_server.kit.dates import DATE, dates_in, has_date, parse_date, show_date
from paperagent_server.kit.textmatch import (
    fold,
    paragraphs,
    quote_found,
    quoted_span,
    sentence_spans,
    sentences,
    stems,
    words,
)
from paperagent_server.legal import terms


def test_a_date_is_read_whichever_way_it_is_written():
    assert dates_in("il 03/09/2026, il 3/9/2026 e il 3 settembre 2026") == {date(2026, 9, 3)}
    assert dates_in("dal 1° marzo 2026") == {date(2026, 3, 1)}
    assert dates_in("il 31/02/2026 non esiste, 12/13/2026 nemmeno") == set()
    assert dates_in("R.G. 123/45/20266") == set()  # digits around it: not a date


def test_a_date_is_found_and_written_one_way():
    assert has_date("scadenza il 3 settembre 2026", date(2026, 9, 3))
    assert has_date("scadenza il 03/09/2026", date(2026, 9, 3))
    assert not has_date("scadenza il 13/09/2026", date(2026, 9, 3))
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
    assert {60_000, 140_000, 4_000, 104_000, 126_880} <= values  # difference, sum, CPA, + CPA, + CPA + IVA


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
    assert not quote_found(slipped, LASTRICO)  # verbatim only: the slip cuts the longest run in two
    assert quoted_span(slipped, LASTRICO) == (
        "le infiltrazioni provenivano dal lastrico solare, la cui manutenzione spettava al condominio, e che il danno "
        "all'appartamento sottostante si era prodotto")
    assert quoted_span("il danno all'appartamento sottostante si era prodotto", LASTRICO) == (
        "il danno all'appartamento sottostante si era prodotto")


def test_a_slip_that_changes_the_meaning_is_not_the_passage():
    for changed in (
            "le infiltrazioni non provenivano dal lastrico solare, la cui manutenzione spettava al condominio, e che",
            "e che il danno all'appartamento sottostante si era prodotto nell'inverno del 2017",
            "le infiltrazioni provenivano dal tetto, la cui riparazione spettava al condominio, e che il danno",  # two words
            "il danno all'appartamento sottostante era prodotto",  # short: no room for a slip
            "secondo il consulente il condominio doveva curare il lastrico da cui provenivano le infiltrazioni"):
        assert quoted_span(changed, LASTRICO) is None, changed


def test_a_sentence_does_not_end_at_an_abbreviation_or_a_figure():
    text = "Ai sensi dell'art. 1219 c.c. il debitore è in mora. Deve 800.000 euro; paghi entro il 3/9/2026\nCiao"
    assert sentences(text) == ["Ai sensi dell'art. 1219 c.c. il debitore è in mora.", "Deve 800.000 euro;",
                               "paghi entro il 3/9/2026", "Ciao"]
    assert [text[a:b] for a, b in sentence_spans(text)] == sentences(text)


def test_stems_and_paragraphs():
    assert stems("confisca per equivalente ex art. 19") == ["confisc", "equival"]
    assert stems("somma della confisca", skip=frozenset({"somma", "della"})) == ["confisc"]
    assert paragraphs("uno\n\n  \ndue\ntre") == ["uno", "due\ntre"]


def test_a_day_count_is_fixed_in_place_keeping_the_lines():
    text = "Primo.\nIl 12/03/2026, 25 giorni dopo la consegna del 20/02/2026, ha scritto (art. 5 c.c.).\n\nFine."
    fixed, n = terms.fix_day_counts(text)
    assert n == 1
    assert fixed == text.replace("25 giorni", "20 giorni")


def test_a_written_date_is_fixed_like_a_numeric_one():
    # The checks read "3 settembre 2026" too: a date in words is a date the document states.
    call = Call("create_document", {"pages": [{"blocks": [{"type": "paragraph", "text": "Notificato il 3 settembre 2026."}]}]},
                {"ok": True})
    assert invented("notificato il 03/09/2026", None, [call], "06/10/2026") == []
    assert "04/09/2026" in " ".join(invented("notificato il 03/09/2026", None,
                                             [Call(call.name, {"pages": [{"blocks": [
                                                 {"type": "paragraph", "text": "Notificato il 4 settembre 2026."}]}]},
                                                 {"ok": True})], "06/10/2026"))
