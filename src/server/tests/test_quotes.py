"""A quote is checked on the page, and the page named is the one it is on."""

from paperagent_server.agent.support import judge, page_of
from paperagent_server.kit.textmatch import quote_found

PAGES = {
    4: "Nel fatto la difesa sostiene che il teste non era attendibile.",
    7: "La Corte ritiene che la credibilità del teste sia stata vagliata con rigore dal giudice di merito, "
       "e rigetta il motivo.",
    8: "Le spese seguono la soccombenza.",
}


def test_an_accent_typed_as_an_apostrophe_is_the_same_word():
    assert quote_found("la credibilita' del teste sia stata vagliata", PAGES[7])
    assert not quote_found("la credibilita' del teste non fu vagliata affatto", PAGES[7])


def test_the_page_is_where_the_passage_is_not_where_the_model_says():
    passage = "la credibilità del teste sia stata vagliata con rigore"
    assert page_of(passage, PAGES, 7) == 7
    assert page_of(passage, PAGES, 4) == 7
    assert page_of(passage, PAGES, "sette") == 7
    assert page_of("rigetta il motivo. Le spese seguono la soccombenza", PAGES, 2) == 7
    assert page_of("la Corte accoglie il ricorso", PAGES, 7) == 0


def test_the_judge_names_the_page_of_the_passage():
    found = [{"page": 1, "block": 1, "sentence": "La Corte ritiene vagliata la credibilità del teste.", "cites": [4]}]
    data = {"affermazioni": [{"n": 1, "passo": "la credibilità del teste sia stata vagliata con rigore",
                              "pagina": 4, "supporto": "espresso", "riscrittura": ""}]}
    claims, _ = judge(found, data, PAGES, None)
    assert claims[0]["verdict"] == "espresso"
    assert claims[0]["source_page"] == 7
