"""The document the 9B is writing, shown while it writes it (rfc/114 §3)."""

import json

import pytest

from daylex_server.agent.drafts import Drafts, markdown, opened

LETTER = {"title": "Diffida", "subtitle": "Raccomandata A/R", "pages": [{"title": "Pagamento", "blocks": [
    {"type": "heading", "text": "Premesso che"},
    {"type": "paragraph", "text": "Il fornitore ha emesso la fattura n. 12, scaduta il 30/09/2026."},
    {"type": "bullets", "items": ["primo sollecito del 10/10", "secondo | sollecito del 20/10"]},
    {"type": "table", "columns": ["Fattura", "Importo"], "rows": [["n. 12", "1.200 €"], ["n. 14", "  800 € "]],
     "caption": "Totale 2.000 €"},
    {"type": "quote", "text": "Il debitore che non esegue esattamente la prestazione dovuta", "author": "art. 1218 c.c."},
    {"type": "callout", "title": "Termine", "text": "Quindici giorni dal ricevimento."}]}]}
SHOWN = """# Diffida

Raccomandata A/R

## Pagamento

### Premesso che

Il fornitore ha emesso la fattura n. 12, scaduta il 30/09/2026.

- primo sollecito del 10/10
- secondo | sollecito del 20/10

| Fattura | Importo
| --- | --- |
| n. 12 | 1.200 €
| n. 14 | 800 €

Totale 2.000 €

> Il debitore che non esegue esattamente la prestazione dovuta
> — art. 1218 c.c.

> Termine
> Quindici giorni dal ricevimento."""


@pytest.mark.parametrize(("text", "value"), [
    ("", None),
    ("  ", None),
    ('{"title": "Diff', {"title": "Diff"}),
    ('{"title": "Diffida", "pa', {"title": "Diffida"}),
    ('{"title": "Diffida", "pages":', {"title": "Diffida"}),
    ('{"n": 12', {}),
    ('{"n": 12,', {"n": 12}),
    ('{"ok": tr', {}),
    ('{"rows": [[1, 2', {"rows": [[1]]}),
    ('{"t": "a\\u00e', {"t": "a"}),
    ('{"t": "a\\', {"t": "a"}),
    ('{"t": "\\ud83d\\ude00 ok"}', {"t": "😀 ok"}),
    ('{"t": "\\ud83d', {"t": ""}),
    ('{"t": "riga\\nnuova \\"x\\""}', {"t": 'riga\nnuova "x"'}),
])
def test_a_json_text_cut_anywhere_is_read_as_far_as_it_goes(text, value):
    assert opened(text) == value


def test_a_whole_json_text_reads_as_json_does():
    whole = json.dumps(LETTER, ensure_ascii=True)
    assert opened(whole) == json.loads(whole)


def test_a_document_reads_as_markdown():
    assert markdown("create_document", LETTER) == SHOWN
    assert markdown("add_table", {"columns": ["A"], "rows": [["1"]]}) == "| A\n| --- |\n| 1"
    assert markdown("replace_text", {"find": "vecchio", "replace": "nuovo"}) == "nuovo"
    assert markdown("insert_block", {"block": {"type": "heading", "text": "Conclusioni"}}) == "### Conclusioni"
    assert markdown("create_document", "not arguments") == ""


def test_the_draft_only_goes_on_at_its_end_while_the_model_writes():
    whole = json.dumps(LETTER, ensure_ascii=False)
    drafts, events = Drafts(), []
    for end in range(1, len(whole) + 1, 7):
        if (event := drafts.follow("create_document", whole[:end])) is not None:
            events.append(event)
    if (event := drafts.follow("create_document", whole)) is not None:
        events.append(event)
    assert [e["reset"] for e in events] == [True] + [False] * (len(events) - 1)
    assert "".join(e["text"] for e in events) == SHOWN
    assert all(e == {"type": "draft", "name": "create_document", "text": e["text"], "reset": e["reset"], "call": 0}
               for e in events)


def test_a_draft_starts_again_when_what_was_shown_reads_differently():
    drafts = Drafts()
    assert drafts.follow("create_document", '{"title": "Diffida"') == {
        "type": "draft", "name": "create_document", "text": "# Diffida", "reset": True, "call": 0}
    assert drafts.follow("create_document", '{"title": "Diffida"}') is None  # nothing new
    assert drafts.follow("add_page", '{"page": {"title": "Seconda"') == {
        "type": "draft", "name": "add_page", "text": "## Seconda", "reset": True, "call": 0}


def test_each_call_of_a_generation_is_a_draft_of_its_own():
    # Two edits in one generation (rfc/117): the second is a new draft, even with the same text, never the first's.
    drafts = Drafts()
    block = '{"page": 1, "content": {"type": "paragraph", "text": "Il termine è di quindici giorni."}}'
    first = drafts.follow("update_block", block, 0)
    second = drafts.follow("update_block", block, 1)
    assert first is not None and second is not None
    assert (first["call"], second["call"]) == (0, 1)
    assert second["reset"] and second["text"] == first["text"]
    assert drafts.follow("update_block", block, 1) is None


def test_a_heading_takes_its_own_level_once_written():
    assert markdown("insert_block", {"block": {"type": "heading", "text": "Fatto", "level": 2}}) == "#### Fatto"
    assert markdown("insert_block", {"block": {"type": "heading", "text": "Fatto", "level": 3}}) == "##### Fatto"
    assert markdown("insert_block", {"block": {"type": "heading", "text": "Fatto", "level": 9}}) == "### Fatto"
    whole = '{"block": {"type": "heading", "text": "Premesso che", "level": 2}}'
    drafts, shown = Drafts(), ""
    for end in range(1, len(whole) + 1):
        if (event := drafts.follow("insert_block", whole[:end])) is not None:
            shown = event["text"] if event["reset"] else shown + event["text"]
    assert shown == "#### Premesso che"


def test_a_call_that_writes_no_text_has_no_draft():
    drafts = Drafts()
    assert drafts.follow("read_document", '{"pages": [1]}') is None
    assert drafts.follow("create_document", '{"pages": [{"blocks": []}]}') is None
    assert drafts.shown == ""
