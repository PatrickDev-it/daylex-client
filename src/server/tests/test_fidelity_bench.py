"""The fidelity bench (evals.fidelity) judges a reading to the character: these pin how it tells a figure read whole
from one read with its spacing changed, one altered by a character and one missing, and that the values it invents
carry valid check characters, so a reading it calls wrong is wrong."""

import random

import pytest
from doc_extract import identifiers

from evals import fidelity


@pytest.mark.parametrize(("token", "text", "verdict"), [
    ("1.250,00", "il saldo di € 1.250,00 al", "exact"),
    ("IT60 X054 2811", "IBAN IT60X0542811 intestato", "exact"),  # the spaces of a grouped code may go
    ("1.250,00", "il saldo di € 1. 250,00 al", "spacing"),
    ("1.250,00", "il saldo di € 1.250,001 al", "altered"),  # run on into its footnote mark
    ("1.250,00", "il saldo di € 1.256,00 al", "altered"),
    ("27/08/2022", "scade il 27/08/20223.", "altered"),
    ("1.250,00", "il saldo è stato pagato", "missing"),
])
def test_a_token_is_exact_spaced_altered_or_missing(token, text, verdict):
    assert fidelity.token_class(token, text)[0] == verdict


def test_a_row_is_whole_only_when_one_line_holds_its_cells_in_order():
    row = ["14/03/2024", "Bonifico", "8.438,20"]
    assert fidelity.row_whole(row, "14/03/2024 | Bonifico | 8.438,20\n")
    assert not fidelity.row_whole(row, "14/03/2024 | Bonifico\n8.438,20")
    assert not fidelity.row_whole(row, "Bonifico 14/03/2024 8.438,20")


def test_the_invented_identifiers_pass_their_checks():
    rng = random.Random(7)
    for _ in range(100):
        values = f"{fidelity.codice_fiscale(rng)} P.IVA {fidelity.partita_iva(rng)} {fidelity.iban(rng)}"
        assert identifiers.verify(values) == identifiers.Verified(values)
