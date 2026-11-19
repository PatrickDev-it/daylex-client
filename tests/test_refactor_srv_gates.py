"""Guards for the srv-gates refactor: one definition per rule, one block enumerator."""

from __future__ import annotations

import inspect

from paperagent_server.agent import checks, critique
from paperagent_server.casefile import outline
from paperagent_server.kit import amounts


def test_grouped_whole_pattern_has_one_definition():
    # has_amount and the "stated as total" probe both build the thousands-dot pattern from amounts.whole_pattern
    assert amounts.whole_pattern(1845000) == r"18\.?450"
    assert amounts.whole_pattern(500) == "5"
    assert 'split(",")' not in inspect.getsource(checks)
    assert amounts.has_amount("totale 18.450,00 €", 1845000)
    assert checks._stated_as_total("importo complessivo di 18.450 €", 1845000)


def test_located_is_derived_from_document_blocks():
    doc = {"pages": [{"blocks": [{"type": "paragraph", "text": " a   b "}, {"type": "paragraph", "text": ""}, "x"]}]}
    assert [(p, b) for p, b, _ in checks.document_blocks(doc)] == [(1, 1), (1, 2)]
    assert critique.located(doc) == [(1, 1, "a b")]
    assert critique.located(None) == [] and checks.document_blocks(None) == []


def test_unused_page_label_stays_removed():
    assert not hasattr(outline, "page_label")


def test_every_app_tool_has_a_docsim_handler():
    from paperagent_server import docsim, tools

    app_tools = {t.name for t in tools.TOOLS if t.runs_on == "app"} - set(tools.WHATSAPP_TOOLS) - {"create_document"}
    assert set(docsim.TOOL_HANDLERS) == app_tools
    assert docsim.DocSim().execute("nope", {})["summary"] == "Nessun documento aperto."
    assert docsim.DocSim({"pages": []}).execute("nope", {})["summary"] == 'Strumento sconosciuto "nope".'


def test_collapse_and_privacy_lists_live_in_one_place():
    from paperagent_server.kit import lexicon, textmatch

    assert textmatch.collapse("  a \n\t b  ") == "a b"
    assert lexicon.PRIVATE_HEAD.search("NOTE RISERVATE") and lexicon.PLAN_HEAD.search("Piano")
    assert "cliente" in lexicon.COMMON_WORDS
    for name in ("PRIVATE_HEAD", "PLAN_HEAD", "COMMON_WORDS"):
        assert getattr(checks, name) is getattr(lexicon, name)


def test_same_attempt_recognises_a_missing_page_or_block():
    from paperagent_server.agent.checks import Call
    from paperagent_server.agent.gates import same_attempt

    gone_page = Call("update_block", {"page": 9, "block": 1, "content": {"a": 1}},
                     {"ok": False, "summary": "La pagina 9 non esiste (2 pagine)."})
    assert same_attempt(gone_page, "update_block", {"page": 9, "block": 1, "content": {"b": 2}})
    gone_block = Call("update_block", {"page": 1, "block": 7, "content": {"a": 1}},
                      {"ok": False, "summary": "Il blocco 7 non esiste a pagina 1 (2 blocchi)."})
    assert same_attempt(gone_block, "update_block", {"page": 1, "block": 7, "content": {"b": 2}})
    assert not same_attempt(gone_block, "update_block", {"page": 1, "block": 8, "content": {"a": 1}})
