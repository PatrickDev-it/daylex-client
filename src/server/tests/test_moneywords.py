import pytest

from daylex_server.agent.checks import unchanged_block
from daylex_server.agent.gates import CALL_GATES, Kind
from daylex_server.kit.moneywords import inconsistent_money_words, italian_integer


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


def test_a_heading_level_change_is_not_a_no_op() -> None:
    document = {"pages": [{"blocks": [{"type": "heading", "level": 1, "text": "Titolo"}]}]}
    assert unchanged_block(document, [], {"page": 1, "block": 1,
                                          "content": {"type": "heading", "level": 2, "text": "Titolo"}}) is None
