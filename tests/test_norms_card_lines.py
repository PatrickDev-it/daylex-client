"""rfc/046 C1: the norms card is composed by code from the library, and the model writes one line per norm.

Today the model writes, for every norm, what it says, how it applies, why this one and a verdict - up to 600
characters each, 44-67 s of a run at 28.6 tokens/s - and then the rejected neighbours with their reasons. What the
library holds (the reference, the rubrica, the act, the text, the date in force, the neighbours) it holds already, and
what an article says is its own opening: with the switch on the model writes the line that applies it to the facts,
and the verdict. The card the app renders and the digest the next turns read keep their shape.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import sqlite3
from contextlib import aclosing
from pathlib import Path
from typing import Any

from test_runs import ScriptedModel, _settings

from paperagent_server import protocol
from paperagent_server.agent import context
from paperagent_server.agent.admission import Admission
from paperagent_server.agent.pipeline import Phases
from paperagent_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from paperagent_server.agent.scheduler import Scheduler
from paperagent_server.casefile import analysis
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.config import RFC046_FLAGS, Settings
from paperagent_server.legal import build
from paperagent_server.legal.library import Library
from paperagent_server.protocol import Component

PROMPT = "La PEC di contestazione dei vizi del 20 marzo 2026 è tempestiva? Il bene è stato consegnato il 2 marzo 2026."
REPLY = ("Il compratore decade dalla garanzia se non denuncia i vizi entro otto giorni dalla scoperta (art. 1495 c.c.); "
         "la garanzia opera per i vizi che rendono la cosa inidonea all'uso (art. 1490 c.c.).")
CASE = "[verbale.pdf, p. 1]\nLa merce è stata consegnata il 2 marzo 2026. I vizi sono stati scoperti il 5 marzo 2026."
SOURCES = "art. 1495 c.c. art. 1497 c.c. art. 1667 c.c."
LAW = {
    "1490": ("Garanzia per i vizi della cosa venduta",
             "Il venditore è tenuto a garantire che la cosa venduta sia immune da vizi che la rendano inidonea all'uso "
             "a cui è destinata o ne diminuiscano in modo apprezzabile il valore. Il patto con cui si esclude o si "
             "limita la garanzia non ha effetto, se il venditore ha in mala fede taciuto al compratore i vizi."),
    "1495": ("Termini e condizioni per l'azione",
             "Il compratore decade dal diritto alla garanzia, se non denunzia i vizi al venditore entro otto giorni "
             "dalla scoperta, salvo il diverso termine stabilito dalle parti o dalla legge. La denunzia non è "
             "necessaria se il venditore ha riconosciuto l'esistenza del vizio o l'ha occultato. L'azione si "
             "prescrive, in ogni caso, in un anno dalla consegna."),
    "1497": ("Mancanza di qualità",
             "Quando la cosa venduta non ha le qualità promesse ovvero quelle essenziali per l'uso a cui è destinata, "
             "il compratore ha diritto di ottenere la risoluzione del contratto secondo le disposizioni generali sulla "
             "risoluzione per inadempimento, purché il difetto di qualità ecceda i limiti di tolleranza stabiliti "
             "dagli usi."),
    "1667": ("Difformità e vizi dell'opera",
             "L'appaltatore è tenuto alla garanzia per le difformità e i vizi dell'opera. La garanzia non è dovuta "
             "se il committente ha accettato l'opera e le difformità o i vizi erano da lui conosciuti o facilmente "
             "riconoscibili, purché in questo caso non siano stati in mala fede taciuti dall'appaltatore."),
}

# The request the model got before the switch existed: messages, schema and output limit of the fixture's norms card,
# digested at 40fabf5. With the switch off they stay these exact bytes.
BEFORE_SWITCH = "da55f5d3ba1717fef3b87ea75d43856c99db378277e727bf1af55086bed4f6e0"
SYSTEM_BEFORE_SWITCH = "0d5a8de913005b408f985ec15fac5b4c1fce56b03c41041f9698f2a9edbb624b"

# What the model writes with the switch off (a typical card: two norms, two neighbours) and with it on.
FULL = {
    "norme": [
        {"norma": "art. 1495 c.c.",
         "sintesi": "Il compratore perde la garanzia se non denuncia i vizi al venditore entro otto giorni dalla "
                    "scoperta; l'azione si prescrive in un anno dalla consegna.",
         "collegamento": "I vizi sono stati scoperti il 5 marzo 2026 e la PEC di contestazione è del 20 marzo 2026: "
                         "sono trascorsi 15 giorni, oltre gli 8 previsti. La denuncia è tardiva, salvo che il "
                         "venditore abbia riconosciuto o occultato il vizio, circostanza che dagli atti non risulta.",
         "perche": "È la norma che regola il termine di denuncia nella vendita, che è il rapporto del caso; l'art. 1667 "
                   "c.c. riguarda l'appalto e qui non c'è un'opera commissionata ma una fornitura di merce.",
         "pertinenza": "piena"},
        {"norma": "art. 1490 c.c.",
         "sintesi": "Il venditore garantisce che la cosa sia immune da vizi che la rendano inidonea all'uso o ne "
                    "riducano il valore; il patto di esclusione non vale se i vizi sono stati taciuti in mala fede.",
         "collegamento": "Le crepe indicate nel verbale rendono i pannelli inidonei all'uso previsto dal contratto: "
                         "il presupposto della garanzia c'è, ma la sua azione dipende dalla denuncia nei termini.",
         "perche": "Fonda il diritto alla garanzia che l'art. 1495 c.c. subordina al termine; senza di essa il "
                   "termine non avrebbe oggetto, quindi le due norme operano insieme.",
         "pertinenza": "piena"}],
    "scartate": [
        {"norma": "art. 1497 c.c.",
         "motivo": "Riguarda la mancanza di qualità promesse; qui il difetto è un vizio materiale, non una qualità "
                   "convenuta che manca, quindi non si applica se non in via subordinata."},
        {"norma": "art. 1667 c.c.",
         "motivo": "Disciplina i vizi dell'opera nell'appalto; il rapporto è una vendita di merce già prodotta e "
                   "consegnata, perciò la norma non si applica a questi fatti."}]}
LINES = {
    "norme": [
        {"norma": "art. 1495 c.c.",
         "collegamento": "Vizi scoperti il 5 marzo 2026, PEC del 20 marzo: 15 giorni, oltre gli 8 previsti, quindi "
                         "denuncia tardiva, salvo riconoscimento o occultamento del vizio che non risulta.",
         "pertinenza": "piena"},
        {"norma": "art. 1490 c.c.",
         "collegamento": "Le crepe del verbale rendono i pannelli inidonei all'uso: il presupposto della garanzia c'è, "
                         "ma l'azione dipende dalla denuncia tempestiva.",
         "pertinenza": "piena"}],
    "scartate": [
        {"norma": "art. 1497 c.c.", "motivo": "Riguarda qualità promesse mancanti; qui il difetto è un vizio materiale."},
        {"norma": "art. 1667 c.c.", "motivo": "Disciplina l'appalto; il rapporto è una vendita di merce già consegnata."}]}
CHARS_PER_TOKEN = 3.0  # Italian JSON with its digits and quotes, rounded down: the same ratio on both sides


def make_library(tmp_path: Path) -> Library:
    path = tmp_path / "legal.sqlite"
    if not path.exists():
        with sqlite3.connect(path) as db:
            db.executescript(build.SCHEMA)
            act = db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source, vigenza) "
                             "VALUES('c.c.', 'Codice civile', 'urn:nir:stato:regio.decreto:1942-03-16;262', 'R.D.', "
                             "'262', 1942, 1, 'normattiva-api', '2026-01-01')").lastrowid
            for num, (rubrica, text) in LAW.items():
                db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, ?, ?, ?, ?)",
                           (act, num, f"Art. {num}", rubrica, text))
    return Library(path)


def norms_of(library: Library) -> tuple[list[analysis.Norm], list[Any]]:
    norms = analysis.cited_norms(library, REPLY, {}, frozenset())
    return norms, analysis.alternatives(library, SOURCES, norms)


def request_digest(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def conforms(data: Any, schema: dict[str, Any]) -> bool:
    """Whether `data` is inside the part of JSON schema these cards use: objects, arrays, strings, integers, enums."""
    if "enum" in schema:
        return data in schema["enum"]
    if schema["type"] == "integer":
        return isinstance(data, int) and schema.get("minimum", 0) <= data <= schema.get("maximum", 10**9)
    if schema["type"] == "string":
        return isinstance(data, str) and schema.get("minLength", 0) <= len(data) <= schema.get("maxLength", 10**9)
    if schema["type"] == "array":
        return (isinstance(data, list) and schema.get("minItems", 0) <= len(data) <= schema.get("maxItems", 10**9)
                and all(conforms(item, schema["items"]) for item in data))
    return (isinstance(data, dict) and set(data) == set(schema["required"]) <= set(schema["properties"])
            and all(conforms(data[key], schema["properties"][key]) for key in data))


class Recorder(ScriptedModel):
    """A scripted model that keeps what each structured request asked for: its messages, schema and output limit."""

    def __init__(self, script: list[tuple[Any, ...]]) -> None:
        super().__init__(script)
        self.asked: list[tuple[Any, ...]] = []

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):  # type: ignore[no-untyped-def]
        self.asked.append((json.loads(json.dumps(messages)), schema, max_tokens))
        async for item in super().stream(messages, tools, max_tokens, sampling, schema, tool_choice):
            yield item


def explain(tmp_path: Path, answers: list[dict[str, Any]], **settings: Any) -> tuple[list[dict[str, Any]], Recorder]:
    """The norms card of a run on the fixture, answered by `answers`: its events and what the model was asked."""
    cfg = dataclasses.replace(_settings(tmp_path), ctx_per_slot=32768, **settings)
    library, store = make_library(tmp_path), Store(cfg.fascicoli_dir)
    model = Recorder([("text", json.dumps(a, ensure_ascii=False)) for a in answers])
    phases = Phases(Scheduler(cfg, model), Admission(cfg, model, library, store), library, store)  # type: ignore[arg-type]
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=PROMPT, request=PROMPT,
                conversation=PROMPT, passages=CASE, sources=SOURCES)
    run = Run(plan, RunState(messages=[]), RunMetrics(), Session("s"))

    async def events() -> list[dict[str, Any]]:
        async with aclosing(phases.explain(run, REPLY, [])) as stream:
            return [e async for e in stream]

    return asyncio.run(events()), model


def card(events: list[dict[str, Any]]) -> dict[str, Any]:
    return next(e["props"] for e in events if e.get("type") == "ui" and e["component"] == Component.NORMS)


def test_with_the_switch_off_the_model_is_asked_what_it_was_asked_before(tmp_path: Path) -> None:
    norms, others = norms_of(make_library(tmp_path))
    messages = analysis.norms_messages(PROMPT, REPLY, "", CASE, norms, others)
    assert request_digest(messages, analysis.norms_schema(norms, others), analysis.NORMS_MAX_TOKENS) == BEFORE_SWITCH
    assert hashlib.sha256(analysis.NORMS_SYSTEM.encode()).hexdigest() == SYSTEM_BEFORE_SWITCH
    # And what the run really sends, whole: the same messages, the same schema, the same output limit.
    events, model = explain(tmp_path, [FULL])
    assert len(model.asked) == 1 and request_digest(*model.asked[0]) == BEFORE_SWITCH
    row = card(events)["norms"][0]
    assert row["summary"] == FULL["norme"][0]["sintesi"] and row["why"] == FULL["norme"][0]["perche"]


def test_with_the_switch_on_the_model_writes_a_line_per_norm_and_the_library_the_rest(tmp_path: Path) -> None:
    events, model = explain(tmp_path, [LINES], norms_card_lines=True)
    (messages, schema, limit), = model.asked
    item = schema["properties"]["norme"]["items"]
    assert list(item["properties"]) == ["norma", "collegamento", "pertinenza"] == item["required"]
    assert item["properties"]["collegamento"]["maxLength"] == analysis.NORMS_LINE_CHARS
    assert schema["properties"]["scartate"]["maxItems"] == 2 and limit < analysis.NORMS_MAX_TOKENS // 2
    assert messages[0]["content"] == analysis.NORMS_LINES_SYSTEM != analysis.NORMS_SYSTEM
    library = make_library(tmp_path)
    for row, written in zip(card(events)["norms"], LINES["norme"], strict=True):
        article = library.article("c.c.", row["ref"].split()[1])
        assert article is not None
        # What is data comes from the library and the code; the one line and the verdict are the model's.
        assert row["summary"] == analysis.lead(article) and row["summary"] in article.text
        assert (row["rubrica"], row["act"], row["vigenza"], row["url"], row["text"]) == (
            article.rubrica, article.title, article.vigenza, article.url, article.text)
        assert row["link"] == written["collegamento"] and row["why"] == "" and row["fit"] == "full"
    assert [d["ref"] for d in card(events)["discarded"]] == ["art. 1497 c.c.", "art. 1667 c.c."]
    assert card(events)["discarded"][0]["reason"] == LINES["scartate"][0]["motivo"]


def test_the_card_and_the_digest_keep_their_shape_with_the_switch_on(tmp_path: Path) -> None:
    on, _ = explain(tmp_path, [LINES], norms_card_lines=True)
    off, _ = explain(tmp_path, [FULL])
    for props in (card(on), card(off)):
        protocol.PROPS[Component.NORMS].model_validate(props)
    assert card(on).keys() == card(off).keys() and card(on)["norms"][0].keys() == card(off)["norms"][0].keys()
    assert card(on)["discarded"][0].keys() == card(off)["discarded"][0].keys()
    # What the later turns read: the head the history parser and the digest filter look for, one line per norm.
    digest = card(on)["digest"]
    assert digest.startswith(analysis.DIGEST_HEAD + " art. 1495 c.c.; art. 1490 c.c.]\n- art. 1495 c.c.: ")
    assert analysis.explained_in([{"content": f"La risposta.\n{digest}"}]) == {"art. 1495 c.c.", "art. 1490 c.c."}
    assert context._DIGEST.match(digest) and card(off)["digest"].splitlines()[0] == digest.splitlines()[0]


def test_the_library_says_what_an_article_says_in_its_own_words(tmp_path: Path) -> None:
    article = make_library(tmp_path).article("c.c.", "1495")
    assert article is not None
    lead = analysis.lead(article)
    assert lead.endswith(".") and lead in article.text and 0 < len(lead) <= analysis.LEAD_CHARS
    assert analysis.lead(dataclasses.replace(article, text="Parola " * 100)).endswith(" …")  # no full stop to end at


def test_a_card_on_lines_is_under_half_the_tokens_and_its_limit_holds_the_longest_one(tmp_path: Path) -> None:
    norms, others = norms_of(make_library(tmp_path))
    assert conforms(FULL, analysis.norms_schema(norms, others))  # the typical outputs are inside their grammar
    assert conforms(LINES, analysis.norms_schema(norms, others, True))
    assert not conforms(FULL, analysis.norms_schema(norms, others, True))
    old, new = (len(json.dumps(d, ensure_ascii=False)) for d in (FULL, LINES))
    print(f"norms card: {old} -> {new} characters, {old / CHARS_PER_TOKEN:.0f} -> {new / CHARS_PER_TOKEN:.0f} tokens, "
          f"{old / CHARS_PER_TOKEN / 28.6:.0f} s -> {new / CHARS_PER_TOKEN / 28.6:.0f} s at 28.6 tok/s")
    assert new < old * 0.5
    # The limit holds the schema's longest output (2.5 characters a token), with every string at its maximum.
    limit = analysis.norms_max_tokens(norms, others, True)
    worst = {"norme": [{"norma": n.article.citation, "collegamento": "x" * analysis.NORMS_LINE_CHARS,
                        "pertinenza": "non pertinente"} for n in norms],
             "scartate": [{"norma": a.citation, "motivo": "x" * analysis.NORMS_REASON_CHARS} for a in others]}
    assert len(json.dumps(worst)) / 2.5 <= limit < analysis.NORMS_MAX_TOKENS
    assert analysis.norms_max_tokens(norms, others) == analysis.NORMS_MAX_TOKENS


def test_a_wrong_term_in_the_line_is_still_asked_again_once() -> None:
    wrong = {"norme": [{"norma": "art. 1495 c.c.", "pertinenza": "piena", "collegamento":
                        "Dalla consegna sono trascorsi 18 giorni: il termine di 8 giorni è rispettato."}]}
    assert "art. 1495 c.c." in (analysis.norms_errors(wrong) or "")


def test_the_switch_is_one_of_the_rfc046_switches_and_off_by_default() -> None:
    assert RFC046_FLAGS["NORMS_CARD_LINES"] == "norms_card_lines"
    assert Settings.__dataclass_fields__["norms_card_lines"].default is False
