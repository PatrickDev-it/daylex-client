import pytest

from paperagent_server.kit.identifiers import IDENTIFIERS

EXAMPLES = (
    ("Via Roma 12", "Corso Vittorio Emanuele II, 45b"),
    ("P.IVA 01234567890", "partita IVA: IT01234567890"),
    ("RSSMRA80A01H501U", "codice fiscale VRDLGU75C12F205X"),
    ("IT60X0542811101000000123456", "IT60 X054 2811 1010 0000 0123 456"),
    ("studio.rossi@pec.example.it", "a.b+c@mail-x.example.com"),
    ("02 12345678", "+39 06.1234567 oppure 333 1234567"),
)


def test_the_patterns_keep_the_order_of_the_placeholders_that_replace_them():
    assert len(IDENTIFIERS) == len(EXAMPLES) == 6


@pytest.mark.parametrize(("index", "text"), [(i, t) for i, pair in enumerate(EXAMPLES) for t in pair])
def test_each_identifier_is_found_by_its_own_pattern(index, text):
    assert IDENTIFIERS[index].search(text)


@pytest.mark.parametrize("text", [
    "il 12/03/2021 alle 10.30",
    "art. 2043 c.c., comma 1",
    "€ 1.234.567,00",
    "inviata via email il giorno dopo",
    "Via Roma senza numero",
    "Cass. civ. n. 12345/2020",
])
def test_dates_articles_amounts_and_plain_words_are_not_identifiers(text):
    assert not any(p.search(text) for p in IDENTIFIERS)
