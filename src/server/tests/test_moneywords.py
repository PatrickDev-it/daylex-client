import pytest

from daylex_server.agent.checks import Call, fix_call, unchanged_block, unchanged_page
from daylex_server.agent.gates import CALL_GATES, Kind
from daylex_server.kit.moneywords import inconsistent_money_words, italian_integer, one_word


@pytest.mark.parametrize(("number", "words"), [
    (0, "zero"), (1, "uno"), (18, "diciotto"), (21, "ventuno"),
    (28, "ventotto"), (180, "centottanta"), (1080, "milleottanta"),
    (18450, "diciottomilaquattrocentocinquanta"),
    (1_000_000, "unmilione"), (999_999_999, "novecentonovantanovemilioni"
     "novecentonovantanovemilanovecentonovantanove"),
])
def test_italian_integer(number: int, words: str) -> None:
    assert italian_integer(number) == words


def test_refuses_the_live_diffida_mismatch() -> None:
    text = "Il totale dovuto ammonta a 18.450,00 € (diciottomilaquattrocentocinquantacinque euro e 00/100)."
    assert "non coincide" in inconsistent_money_words(text)
    assert next(g for g in CALL_GATES if g.kind == Kind.MONEY_WORDS).budget is None


@pytest.mark.parametrize("text", [
    "18.450,00 € (diciottomilaquattrocentocinquanta euro e 00/100)",
    "€ 18.450,00 (diciottomila quattrocentocinquanta euro e 00/100)",
    "8.200,50 € (ottomiladuecento euro e 50/100)",
    "18.450,00 € (diciottomilaquattrocentocinquanta/00 euro)",
    "18.450,00 € (diciottomilaquattrocentocinquanta/00)",
    "18.450,00 €, che si scrive per esteso: «diciottomilaquattrocentocinquanta euro e zero/100»",
    "18.450,00 € (somma dovuta)",
    "18.450,00 € (diciotto mila quattrocentocinquanta/00)",
    "1.500.000,00 € (un milione cinquecentomila euro e 00/100)",
])
def test_accepts_matching_or_unrelated_parentheses(text: str) -> None:
    assert inconsistent_money_words(text) is None


def test_refuses_mismatched_cents() -> None:
    assert inconsistent_money_words("8.200,50 € (ottomiladuecento euro e 51/100)")
    assert inconsistent_money_words("8.200,50 € (ottomiladuecento/51 euro)")
    assert inconsistent_money_words("18.450,00 € (diciottomilaquattrocentocinquantacinque/00 euro)")
    assert inconsistent_money_words("18.450,00 €, che si scrive per esteso: "
                                    "«diciottomilaquattrocentocinquantadue euro e zero/100»")
    assert inconsistent_money_words("18.450,00 €, ovvero diciottomilaquattrocentocinquantadue euro/00")
    assert inconsistent_money_words("18.450,00 € (diciottoquattrocentocinquanta/00)")
    assert inconsistent_money_words("18.450,00 € (diciotto mila quattrocento/00)")


@pytest.mark.parametrize(("text", "written"), [
    # fix13 run_evals crea_diffida, the 9B: the words agree with the figure and are spelled apart.
    ("un importo complessivo di 18.450,00 € (diciotto mila quattrocentocinquanta/00), entrambe scadute",
     "un importo complessivo di 18.450,00 € (diciottomilaquattrocentocinquanta/00), entrambe scadute"),
    ("€ 18.450,00 (Diciottomila quattrocentocinquanta euro e 00/100) e 8.200,00 € (otto mila duecento euro)",
     "€ 18.450,00 (diciottomilaquattrocentocinquanta euro e 00/100) e 8.200,00 € (ottomiladuecento euro)"),
    # Already one word, words that disagree (the gate's), past a million (milione is a noun): left as written.
    ("18.450,00 € (diciottomilaquattrocentocinquanta euro e 00/100)", None),
    ("18.450,00 € (diciotto mila quattrocento/00)", None),
    ("1.500.000,00 € (un milione cinquecentomila euro e 00/100)", None),
])
def test_the_words_of_an_amount_under_a_million_are_one_word(text: str, written: str | None) -> None:
    assert one_word(text) == (written or text)


def test_the_server_writes_the_words_of_an_amount_as_one_word() -> None:
    block = {"type": "paragraph", "text": "Il totale è di 18.450,00 € (diciotto mila quattrocentocinquanta/00)."}
    args, notes = fix_call("Prepara una diffida per 18.450,00 €.", None, "create_document",
                           {"title": "Diffida", "pages": [{"title": "Diffida", "blocks": [block]}]})
    assert args["pages"][0]["blocks"][0]["text"] == ("Il totale è di 18.450,00 € "
                                                     "(diciottomilaquattrocentocinquanta/00).")
    assert notes == ["importo in lettere scritto in una parola: «diciottomilaquattrocentocinquanta»"]
    # What a replacement looks for stays the document's text, or it would no longer be found.
    spaced = "18.450,00 € (diciotto mila quattrocentocinquanta/00)"
    args, _ = fix_call("Aggiungi gli interessi.", None, "replace_text", {"find": spaced, "replace": f"{spaced} oltre"})
    assert args == {"find": spaced, "replace": "18.450,00 € (diciottomilaquattrocentocinquanta/00) oltre"}


def test_a_heading_level_change_is_not_a_no_op() -> None:
    document = {"pages": [{"blocks": [{"type": "heading", "level": 1, "text": "Titolo"}]}]}
    assert unchanged_block(document, [], {"page": 1, "block": 1,
                                          "content": {"type": "heading", "level": 2, "text": "Titolo"}}) is None


def test_a_page_written_back_as_it_stands_is_a_no_op() -> None:
    """task_bench parere_recesso (rfc/115): the page just created came back seventeen times, each one applied."""
    blocks = [{"type": "heading", "level": 1, "text": "Parere"}, {"type": "paragraph", "text": "Il recesso è ammesso."}]
    created = Call("create_document", {"title": "Parere", "pages": [{"title": "Parere", "blocks": blocks}]}, {"ok": True})
    assert "è già esattamente così" in (unchanged_page(None, [created], {"page": 1, "blocks": blocks}) or "")
    longer = [*blocks, {"type": "paragraph", "text": "Serve un preavviso di 90 giorni."}]
    assert unchanged_page(None, [created], {"page": 1, "blocks": longer}) is None
    assert unchanged_page(None, [created], {"page": 1, "title": "Parere breve", "blocks": blocks}) is None
    # A page that is not there is the app's to refuse, in its own words.
    assert unchanged_page(None, [created], {"page": 4, "blocks": blocks}) is None
    assert unchanged_page(None, [], {"page": 1, "blocks": blocks}) is None
