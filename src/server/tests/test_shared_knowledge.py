"""The legal knowledge and the prompt rules several modules share: one registry, one spelling, and the subsets the
checks take of it are subsets."""

import re

import pytest

from paperagent_server.agent.context import SYSTEM_PROMPT
from paperagent_server.agent.intents import ANONYMISE, ASKS_FOR_WORK, OPENS_WITH_WORK
from paperagent_server.agent.playbooks import PLAYBOOKS, PRECEDENT_WRITING, atto_unfinished, request_text
from paperagent_server.agent.runs import SPLIT_NOTE
from paperagent_server.casefile.outline import map_note, sections
from paperagent_server.kit import lexicon
from paperagent_server.kit.constants import OPPOSIZIONE_DI_GIORNI
from paperagent_server.kit.rules import COURT_SPEAKS, refusal, system_note
from paperagent_server.legal import router, terms
from paperagent_server.legal.catalog import CODES, EXTRAS, num_key
from paperagent_server.legal.citations import ANY_RULING, CONSTITUTIONAL, UNVERIFIABLE, UNVERIFIED
from paperagent_server.legal.topics import TOPICS, norms
from paperagent_server.protocol import MAX_PAGE_WORDS

ACTS = {c.key for c in CODES} | {e.key for e in EXTRAS}


@pytest.mark.parametrize("key", sorted(TOPICS))
def test_every_norm_of_a_topic_is_in_an_act_the_library_builds(key):
    for act, num in TOPICS[key].norms:
        assert act in ACTS, (key, act)
        assert re.fullmatch(r"\d+[a-z]*", num_key(num)), (key, num)


def test_the_guides_rest_on_the_registry():
    registered = {n for t in TOPICS.values() for n in t.norms}
    for playbook in PLAYBOOKS:
        assert set(playbook.anchors) <= registered, playbook.key
    assert norms("mora", "interessi_moratori")[0] == ("c.c.", "1219")


def test_a_request_about_a_topic_gets_its_norms():
    assert ("c.p.c.", "645") in router.topic_anchors("opposizione al decreto ingiuntivo notificato ieri")
    assert ("c.c.", "1495") in router.topic_anchors("la denuncia dei vizi della merce è tempestiva?")


def test_the_numbers_of_the_law_are_written_from_the_constants():
    assert f"{OPPOSIZIONE_DI_GIORNI} giorni dalla NOTIFICA" in terms.computed("opposizione a decreto ingiuntivo")
    assert f"al massimo {MAX_PAGE_WORDS} parole" in SPLIT_NOTE
    assert f"al massimo {MAX_PAGE_WORDS} parole" in atto_unfinished("FATTO soltanto")


def test_one_spelling_for_refusals_and_notes():
    assert refusal("manca il totale.") == "Non applicato: manca il totale."
    assert system_note("uno", "due") == "(Sistema: uno\ndue)"
    assert SPLIT_NOTE.startswith("(Sistema: ") and SPLIT_NOTE.endswith(")") and SPLIT_NOTE.count("(Sistema:") == 1
    page = [(1, "SVOLGIMENTO DEL PROCESSO\nIl ricorrente deduce.\nMOTIVI DELLA DECISIONE\nLa Corte rigetta.")]
    assert COURT_SPEAKS in map_note("Cass. 1/2020", sections(page), page) + PRECEDENT_WRITING


def test_the_placeholder_the_prompt_names_is_the_one_the_checks_write():
    assert f'"{UNVERIFIED}"' in SYSTEM_PROMPT
    fixed, replaced = router.fix_case_law("", "come da Cass. civ., sez. III, n. 1234/2020 il danno è risarcibile")
    assert UNVERIFIED in fixed and replaced


def test_case_law_citations():
    assert [m.groups() for m in CONSTITUTIONAL.finditer("Corte cost., sent. n. 194/2018")] == [("194", "2018")]
    assert UNVERIFIABLE.search("Cass. SU n. 38343/2014")
    assert not UNVERIFIABLE.search("Corte cost. n. 194/2018")
    assert ANY_RULING.search("Trib. Milano n. 55/2023").groups() == ("55", "2023")


def test_the_check_lists_are_subsets_of_the_lexicon():
    assert lexicon.ENGLISH_MARKERS <= lexicon.ENGLISH_WORDS
    assert lexicon.ITALIAN_MARKERS <= lexicon.ITALIAN_STOPWORDS
    assert not lexicon.ENGLISH_MARKERS & lexicon.ITALIAN_IN_ENGLISH


def test_a_search_query_is_cut_by_whole_terms():
    query = lexicon.fts_query("risarcimento " * 3 + " ".join(f"parola{i}x" for i in range(400)), max_chars=200)
    assert len(query) <= 200 and query.count('"') % 2 == 0
    assert lexicon.fts_query("dimmi come opporsi", lexicon.ITALIAN_STOPWORDS | lexicon.REQUEST_WORDS,
                             lexicon.VERB_NOUNS) == '"opposiz"*'


def test_guides_and_checks_read_the_same_intent():
    assert ASKS_FOR_WORK.search("Per favore, aggiungi una riga")
    assert OPENS_WITH_WORK.match("Aggiungi la riga del 3/9")
    assert not OPENS_WITH_WORK.match("Il cliente aggiunge che")
    anonymise = next(p for p in PLAYBOOKS if p.key == "anonimizza")
    assert all(ANONYMISE.search(w) for w in anonymise.triggers)
    long = "Fatti: diffida inviata.\n\n" + "x " * 900 + "\n\nRedigi l'atto di opposizione."
    assert request_text(long) == "Redigi l'atto di opposizione."


def test_no_module_spells_a_refusal_by_hand():
    from pathlib import Path

    package = Path(__file__).resolve().parents[1] / "paperagent_server"
    hand = [f"{p.name}:{n}" for p in package.rglob("*.py") if p.name != "rules.py"
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"Non applicato:|\(Sistema:", line)]
    assert hand == []
