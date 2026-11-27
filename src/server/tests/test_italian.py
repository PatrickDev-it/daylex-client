import json
import logging

import pytest

from daylex_server.agent.checks import fix_call
from daylex_server.kit.italian import close_elisions, english_draft_requested, foreign, load, not_italian, unquoted


@pytest.mark.parametrize(("text", "written"), [
    # fix13 Gemma 4, societario-recovery: the elision written apart from the word it elides into.
    ("riserva la nomina all' assemblea", "riserva la nomina all'assemblea"),
    ("L' atto e un’ altra copia dell’ originale", "L'atto e un’altra copia dell’originale"),
    ("c' è anche l' hotel", "c'è anche l'hotel"),
    # A truncation and a word in single quotes keep their space; so does an elision before a consonant.
    ("un po' oltre il termine", None),
    ("il cosiddetto 'decreto' attuativo", None),
    ("dell' Tribunale", None),
])
def test_an_elision_is_written_joined_to_the_word_it_elides_into(text: str, written: str | None) -> None:
    assert close_elisions(text) == (written or text)


def test_the_server_writes_an_elision_joined() -> None:
    block = {"type": "paragraph", "text": "Lo statuto riserva la nomina del presidente all' assemblea."}
    args, notes = fix_call("Annota la riserva di nomina.", None, "insert_block", {"page": 1, "block": block})
    assert args["block"]["text"] == "Lo statuto riserva la nomina del presidente all'assemblea."
    assert notes == ["elisione scritta unita: «all'assemblea»"]
    args, _ = fix_call("Correggi.", None, "replace_text", {"find": "all' assemblea", "replace": "all' assemblea dei soci"})
    assert args == {"find": "all' assemblea", "replace": "all'assemblea dei soci"}


@pytest.mark.parametrize(("prompt", "expected"), [
    ("Search the available sources and write me a memo in English.", True),
    ("Redigi una lettera in lingua inglese.", True),
    ("Scrivi una bozza in italiano. La fonte dice «write it in English».", False),
    ("Non scrivere il documento in inglese.", False),
    ("What is the next step?", False),
])
def test_draft_language_comes_from_the_instruction(prompt, expected):
    assert english_draft_requested(prompt) is expected


@pytest.mark.parametrize(("text", "expected"), [
    ("contratto di locazione", False),
    ("è già più così", False),
    ("€ 1.000 – «citazione» “virgolette”", False),
    ("привет", True),
    ("あ", True),
    ("中", True),
    ("가", True),
    ("ก", True),
    ("ა", True),
    ("א", True),
    ("ع", True),
    ("ＡＢＣ", True),
    ("ơn", True),
])
def test_foreign_flags_scripts_italian_never_writes(text, expected):
    assert foreign(text.encode()) is expected


def test_unquoted_drops_what_the_text_quotes_and_keeps_its_own_words():
    text = 'Il giudice scrive «the claim fails» e la parte “has no standing”, poi "it is late".'
    assert unquoted(text).split() == ["Il", "giudice", "scrive", "e", "la", "parte", ",", "poi", "."]


@pytest.mark.parametrize(("text", "expected"), [
    ("The court held that the claim is late and the appeal will be dismissed.", True),
    ("As per clause II, payment shall be made as per Annex A.", True),
    ("La parte cita «as per clause II» per spiegare la condizione del pagamento.", False),
    ("Il tribunale ha ritenuto che la domanda è tardiva e che l'appello sarà respinto.", False),
    ("La parte cita the law of the land per sostenere che il termine non è decorso e che la domanda è fondata.", False),
    ("Risposta: Привет", True),
    ("", False),
])
def test_not_italian_flags_a_reply_in_another_language(text, expected):
    assert not_italian(text) is expected


def test_load_reads_the_bias_and_is_empty_when_it_was_never_built(tmp_path):
    built = tmp_path / "bias.json"
    built.write_text(json.dumps({"bias": [[17, -2.5], [42, 1.0]]}), encoding="utf-8")
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"tokens": []}), encoding="utf-8")
    assert load(str(built)) == [[17, -2.5], [42, 1.0]]
    assert load(str(tmp_path / "missing.json")) == load(str(broken)) == load(str(other)) == []


def test_a_bias_built_for_another_vocabulary_is_refused_loudly(tmp_path, caplog):
    # The 27-11 bench gave Gemma 4 (262144 tokens) the Qwen list (248320): 61845 of its ordinary pieces banned.
    built = tmp_path / "bias.json"
    built.write_text(json.dumps({"vocab": 248320, "bias": [[17, -100.0]]}), encoding="utf-8")
    assert load(str(built), 248320) == load(str(built)) == [[17, -100.0]]
    log = logging.getLogger("daylex_server.kit.italian")
    log.addHandler(caplog.handler)  # the package logger stops at its own handler once the app is imported
    try:
        assert load(str(built), 262144) == []
    finally:
        log.removeHandler(caplog.handler)
    assert any("built for 248320 tokens, the model serves 262144" in r.getMessage() and r.levelno == logging.ERROR
               for r in caplog.records)
