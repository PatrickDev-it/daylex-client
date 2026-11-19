"""Guards for the srv-legal refactor: each rule that used to be restated lives in one place, and the helpers
extracted from long functions keep the behaviour they were cut from."""

import inspect
from xml.etree import ElementTree

from paperagent_server.agent import playbooks
from paperagent_server.casefile import analysis, matrix
from paperagent_server.kit.constants import SPESE_GENERALI_RATE, pct, percent
from paperagent_server.legal import build, router, terms

AKN_ACT = (
    '<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><body>'
    "<article><num>Art. 1</num><heading>Rubrica uno</heading><paragraph><content><p>Primo testo.</p></content>"
    "</paragraph></article>"
    "<article><num>Art. 2-bis</num><heading>Due</heading><paragraph><content><p>Secondo.</p></content>"
    "</paragraph></article>"
    "</body></act></akomaNtoso>"
)


def test_percent_is_the_number_pct_adds_a_sign_to():
    assert percent(SPESE_GENERALI_RATE) == "15"
    assert pct(SPESE_GENERALI_RATE) == "15%"
    assert pct(0.04) == percent(0.04) + "%"


def test_one_clip_is_shared_by_the_router_the_analysis_and_the_matrix():
    assert router.clip("uno due tre quattro", 10) == "uno due …"
    assert router.clip("breve", 10) == "breve"
    assert router.clip("a; b; c; d", 7, "; ") == "a; b …"
    assert analysis._clip("  uno due tre quattro ", 10) == "uno due …"
    assert matrix.clip is router.clip
    assert "rsplit" not in inspect.getsource(analysis._clip)


def test_page_is_defined_once():
    assert matrix.Page is analysis.Page


def test_filed_documents_are_superseded_by_the_playbooks_that_name_them():
    for playbook in playbooks.PLAYBOOKS:
        if playbook.supersedes:
            assert set(playbooks._FILED) <= set(playbook.supersedes) or playbook.key in playbooks._FILED, playbook.key


def test_one_conclusions_pattern_reads_an_unfinished_act():
    assert playbooks._CONCLUSIONS.search("P.Q.M. condanni")
    assert playbooks._CONCLUSIONS.search("Voglia il Tribunale")
    assert not playbooks._CONCLUSIONS.search("premesso che il debitore")
    assert "voglia" not in inspect.getsource(playbooks.atto_unfinished).lower()


def test_lacks_names_the_document_and_what_it_misses():
    assert playbooks._lacks("alla diffida", []) is None
    said = playbooks._lacks("alla diffida", ["il termine", "l'importo"])
    assert said is not None
    assert "alla diffida manca il termine; l'importo. Aggiungilo e rimanda la chiamata." in said


def test_numbers_in_words_are_the_durations_in_words():
    for word, value in terms._NUMBER_WORDS.items():
        assert terms._DURATION_WORDS[word] == value
    assert terms._number("trenta") == 30
    assert terms._number("trenta", terms._DURATION_WORDS) == 30


def test_the_articles_of_an_act_come_in_the_body_part():
    parts = build._articles_by_part(ElementTree.fromstring(AKN_ACT))
    assert list(parts) == [""]
    assert [a["label"] for a in parts[""]] == ["Art. 1", "Art. 2-bis"]
    assert parts[""][0]["rubrica"] == "Rubrica uno"
    assert parts[""][0]["text"] == "Primo testo."
    assert parts[""][1]["num"] == build.num_key("Art. 2-bis")


def test_an_act_without_a_body_has_no_articles():
    assert build._articles_by_part(ElementTree.fromstring(
        '<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act/></akomaNtoso>')) == {}


def test_what_the_model_wrote_has_its_day_counts_made_right():
    assert analysis._counted({"mossa": "  vai  "}, "mossa") == "vai"
    assert analysis._counted({}, "mossa") == ""
    assert analysis._counted({"mossa": None}, "mossa") == "None"
