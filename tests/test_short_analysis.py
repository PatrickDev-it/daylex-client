"""rfc/046 C2: the case analysis the model writes is the part that needs judgment; the rest the code finds.

Today the model writes, for every link, its id and, for every element, its type, the document and the page it quotes
(the code finds the quote on its page anyway, and moves it when the page is wrong), and for every norm what it says
and why it is the right one (the library has the text): about 3,000 tokens, 105 s at 28.6 tokens/s. With the switch
on the model writes the quotes, the reasoning and the strategies; the code numbers the links, finds each quote in
the case file, names the norms of the links, and puts in what each article says. What goes on to the checks and to
the card is the same: the same shape, verified the same way.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
from contextlib import aclosing
from pathlib import Path
from typing import Any

from test_norms_card_lines import CHARS_PER_TOKEN, Recorder, conforms, make_library, request_digest
from test_runs import _settings

from paperagent_server import protocol
from paperagent_server.agent.admission import Admission
from paperagent_server.agent.pipeline import ANSWERED, Phases
from paperagent_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from paperagent_server.agent.scheduler import Scheduler
from paperagent_server.casefile import analysis
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.config import RFC046_FLAGS, Settings
from paperagent_server.legal.library import Library
from paperagent_server.protocol import Component

PROMPT = "Analizza il caso e trova i collegamenti: assisto Beta S.r.l. contro Alfa S.r.l. sui pannelli difettosi."
DOCS = {
    "contratto.txt": ("CONTRATTO DI FORNITURA tra Alfa S.r.l. (fornitore) e Beta S.r.l. (cliente). Art. 3. Il prezzo "
                      "concordato per i pannelli prefabbricati è di 12.000,00 euro. Art. 4. Il cliente deve "
                      "denunciare i vizi al fornitore entro otto giorni dalla consegna."),
    "verbale.txt": ("VERBALE DI CONSEGNA del 2 marzo 2026. I pannelli prefabbricati sono stati consegnati senza "
                    "riserve. Il cliente ha firmato per ricevuta."),
    "pec.txt": ("PEC del 20 marzo 2026 di Beta S.r.l. ad Alfa S.r.l. Si contestano crepe diffuse sui pannelli e si "
                "chiede la sostituzione della fornitura."),
}
# The model's analysis with the switch off: every field of the schema, written out.
FULL = {
    "parti": {"assistito": "Beta S.r.l.", "controparte": "Alfa S.r.l."},
    "collegamenti": [
        {"id": "C1", "grado": 2, "titolo": "La PEC arriva oltre gli otto giorni del contratto",
         "elementi": [
             {"tipo": "fatto", "doc": 1, "pagina": 1, "testo": "Il cliente deve denunciare i vizi al fornitore entro otto giorni dalla consegna"},
             {"tipo": "fatto", "doc": 2, "pagina": 1, "testo": "VERBALE DI CONSEGNA del 2 marzo 2026"},
             {"tipo": "fatto", "doc": 3, "pagina": 1, "testo": "PEC del 20 marzo 2026 di Beta S.r.l. ad Alfa S.r.l."},
             {"tipo": "norma", "doc": 0, "pagina": 0, "testo": "art. 1495 c.c."}],
         "ragionamento": "La merce è consegnata il 2 marzo 2026 e la contestazione parte il 20 marzo 2026: oltre gli otto "
                         "giorni che il contratto e l'art. 1495 c.c. concedono per denunciare i vizi.",
         "effetto": "sfavorevole"},
        {"id": "C2", "grado": 1, "titolo": "La consegna è senza riserve",
         "elementi": [
             {"tipo": "fatto", "doc": 2, "pagina": 1, "testo": "consegnati senza riserve"},
             {"tipo": "fatto", "doc": 2, "pagina": 1, "testo": "Il cliente ha firmato per ricevuta"}],
         "ragionamento": "Il cliente ha firmato per ricevuta senza riserve: non risulta una contestazione contestuale "
                         "alla consegna.",
         "effetto": "sfavorevole"},
        {"id": "C3", "grado": 1, "titolo": "Le crepe sono contestate ma non provate",
         "elementi": [
             {"tipo": "fatto", "doc": 3, "pagina": 1, "testo": "Si contestano crepe diffuse sui pannelli"},
             {"tipo": "norma", "doc": 0, "pagina": 0, "testo": "art. 1490 c.c."}],
         "ragionamento": "Le crepe sono un vizio che rende i pannelli inidonei all'uso, ma agli atti c'è solo la "
                         "contestazione, non una perizia che le accerti.",
         "effetto": "neutro"}],
    "strategie": [
        {"parte": "assistito", "tipo": "difesa", "titolo": "Vizi occulti o riconosciuti",
         "mossa": "Sostenere che le crepe non erano visibili alla consegna e che il fornitore ha riconosciuto il vizio, "
                  "così che la denuncia non è necessaria.",
         "collegamenti": ["C3"], "contromossa": "Eccepire la decadenza: la PEC è oltre gli otto giorni."},
        {"parte": "controparte", "tipo": "attacco", "titolo": "Decadenza dalla garanzia",
         "mossa": "Eccepire la decadenza dalla garanzia perché la consegna è del 2 marzo 2026 e la denuncia del 20 "
                  "marzo 2026, oltre il termine del contratto.",
         "collegamenti": ["C1", "C2"], "contromossa": "Provare l'occultamento dei vizi o il loro riconoscimento."}],
    "norme": [
        {"norma": "art. 1495 c.c.", "sintesi": "Il compratore decade dalla garanzia se non denuncia i vizi entro otto "
                                                "giorni dalla scoperta; l'azione si prescrive in un anno.",
         "collegamento": "La PEC è del 20 marzo 2026, diciotto giorni dopo la consegna: oltre gli otto giorni.",
         "perche": "È la norma sul termine di denuncia nella vendita, rapporto del caso.", "pertinenza": "piena"},
        {"norma": "art. 1490 c.c.", "sintesi": "Il venditore garantisce che la cosa sia immune da vizi che la rendano "
                                                "inidonea all'uso o ne riducano il valore.",
         "collegamento": "Le crepe diffuse sui pannelli rendono la fornitura inidonea all'uso, se provate.",
         "perche": "Fonda la garanzia che l'art. 1495 c.c. subordina al termine.", "pertinenza": "dubbia"}]}
# The same analysis as the model writes it with the switch on.
SHORT = {
    "parti": FULL["parti"],
    "collegamenti": [
        {"grado": 2, "titolo": FULL["collegamenti"][0]["titolo"],
         "fatti": [e["testo"] for e in FULL["collegamenti"][0]["elementi"] if e["tipo"] == "fatto"],
         "norme": ["art. 1495 c.c."], "ragionamento": FULL["collegamenti"][0]["ragionamento"], "effetto": "sfavorevole"},
        {"grado": 1, "titolo": FULL["collegamenti"][1]["titolo"],
         "fatti": [e["testo"] for e in FULL["collegamenti"][1]["elementi"]],
         "norme": [], "ragionamento": FULL["collegamenti"][1]["ragionamento"], "effetto": "sfavorevole"},
        {"grado": 1, "titolo": FULL["collegamenti"][2]["titolo"],
         "fatti": ["Si contestano crepe diffuse sui pannelli"],
         "norme": ["art. 1490 c.c."], "ragionamento": FULL["collegamenti"][2]["ragionamento"], "effetto": "neutro"}],
    "strategie": FULL["strategie"],
    "norme": [{"norma": n["norma"], "collegamento": n["collegamento"], "pertinenza": n["pertinenza"]}
              for n in FULL["norme"]]}

# The request the model got before the switch existed: messages, schema and output limit of this case, digested at
# 3c55a61 (analysis.py untouched since 40fabf5). With the switch off they stay these exact bytes.
BEFORE_SWITCH = "bda68ccd7b1873aac17067ba8e50921653bca0b038550ebe6e2fa26cb699d1ef"
SYSTEM_BEFORE_SWITCH = "9601d0df99cc5f58ca2387f0316a7c6a76be1cfeca81314e61b1cecde9624e5e"


def case_pages(tmp_path: Path) -> tuple[Library, Store, list[analysis.Page]]:
    library, store = make_library(tmp_path), Store(str(tmp_path / "case"))
    for name, text in DOCS.items():
        store.add("s1", name, "text/plain", text.encode())
    return library, store, store.pages("s1")


def analyse(tmp_path: Path, answers: list[dict[str, Any]], **settings: Any) -> tuple[list[dict[str, Any]], Recorder]:
    """The case analysis of a run on the fixture, answered by `answers`: its events and what the model was asked."""
    cfg = dataclasses.replace(_settings(tmp_path), ctx_per_slot=32768, fascicoli_dir=str(tmp_path / "case"), **settings)
    library, store, _ = case_pages(tmp_path)
    model = Recorder([("text", json.dumps(a, ensure_ascii=False)) for a in answers])
    phases = Phases(Scheduler(cfg, model), Admission(cfg, model, library, store), library, store)  # type: ignore[arg-type]
    plan = Plan(session_id="s1", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=PROMPT, request=PROMPT,
                conversation=PROMPT, analysis=True, doc_names={i: n for i, n in enumerate(DOCS, 1)})
    run = Run(plan, RunState(messages=[]), RunMetrics(), Session("s1"))

    async def events() -> list[dict[str, Any]]:
        async with aclosing(phases.analyse(run)) as stream:
            return [e async for e in stream]

    return asyncio.run(events()), model


def card(events: list[dict[str, Any]]) -> dict[str, Any]:
    return next(e["props"] for e in events if e.get("type") == "ui" and e["component"] == Component.CASE_ANALYSIS)


def test_with_the_switch_off_the_model_is_asked_what_it_was_asked_before(tmp_path: Path) -> None:
    library, _, pages = case_pages(tmp_path)
    chosen = analysis.material(pages, "", analysis.MATERIAL_CHARS)
    messages = analysis.analysis_messages(PROMPT, chosen, analysis.case_sources(library, PROMPT, chosen), 3, {})
    assert request_digest(messages, analysis.analysis_schema(), analysis.ANALYSIS_MAX_TOKENS) == BEFORE_SWITCH
    assert hashlib.sha256(analysis.ANALYSIS_SYSTEM.encode()).hexdigest() == SYSTEM_BEFORE_SWITCH
    # And what the run really sends, whole: the same messages, the same schema, the same output limit.
    events, model = analyse(tmp_path, [FULL])
    assert len(model.asked) == 1 and request_digest(*model.asked[0]) == BEFORE_SWITCH
    assert events[-1] == ANSWERED and len(card(events)["links"]) == 3


def test_with_the_switch_on_the_model_writes_what_takes_judgment(tmp_path: Path) -> None:
    events, model = analyse(tmp_path, [SHORT], short_analysis=True)
    (messages, schema, limit), = model.asked
    link = schema["properties"]["collegamenti"]["items"]
    assert list(link["properties"]) == ["grado", "titolo", "fatti", "norme", "ragionamento", "effetto"] == link["required"]
    # A link holds no more elements than before (6), and at least a fact.
    assert link["properties"]["fatti"]["maxItems"] + link["properties"]["norme"]["maxItems"] == 6
    assert link["properties"]["fatti"]["minItems"] == 1
    norm = schema["properties"]["norme"]["items"]
    assert list(norm["properties"]) == ["norma", "collegamento", "pertinenza"] == norm["required"]
    assert schema["properties"]["strategie"] == analysis.analysis_schema()["properties"]["strategie"]
    assert limit == analysis.ANALYSIS_SHORT_MAX_TOKENS < analysis.ANALYSIS_MAX_TOKENS
    assert messages[0]["content"] == analysis.ANALYSIS_SHORT_SYSTEM != analysis.ANALYSIS_SYSTEM
    assert messages[1:] == analysis.analysis_messages(PROMPT, *_material(tmp_path), 3, {})[1:]  # it reads the same
    assert events[-1] == ANSWERED and card(events)["links"]


def _material(tmp_path: Path) -> tuple[list[analysis.Page], str]:
    library, _, pages = case_pages(tmp_path)
    chosen = analysis.material(pages, "", analysis.MATERIAL_CHARS)
    return chosen, analysis.case_sources(library, PROMPT, chosen)


def test_the_checks_and_the_card_get_the_same_analysis_whichever_way_it_was_written(tmp_path: Path) -> None:
    off, _ = analyse(tmp_path, [FULL])
    on, _ = analyse(tmp_path, [SHORT], short_analysis=True)
    for props in (card(on), card(off)):
        protocol.PROPS[Component.CASE_ANALYSIS].model_validate(props)
    # What the model wrote with ids, types, documents and pages, the code finds: links, quotes (with the document and
    # page they are on), strategies, the parties and the digest the next turns read come out equal.
    for key in ("title", "parties", "links", "strategies", "dropped", "documents", "digest"):
        assert card(on)[key] == card(off)[key], key
    assert [link["id"] for link in card(on)["links"]] == ["C2", "C3", "C1"]  # by degree, as ever
    assert {e["doc"] for link in card(on)["links"] for e in link["elements"] if e["kind"] == "fact"} == {1, 2, 3}
    # The norms: the line, the reference and the verdict as written; what the article says from the library.
    library = make_library(tmp_path)
    for row_on, row_off in zip(card(on)["norms"], card(off)["norms"], strict=True):
        assert {k: v for k, v in row_on.items() if k not in ("summary", "why")} == {
            k: v for k, v in row_off.items() if k not in ("summary", "why")}
        article = library.article("c.c.", row_on["ref"].split()[1])
        assert article is not None and row_on["summary"] == analysis.lead(article) and row_on["why"] == ""


def test_a_quote_the_case_file_does_not_hold_and_a_norm_the_library_does_not_hold_still_go(tmp_path: Path) -> None:
    invented = {**SHORT, "collegamenti": [
        {"grado": 1, "titolo": "Un fatto che non c'è", "fatti": ["Il fornitore ha riconosciuto i vizi per iscritto"],
         "norme": ["art. 1495 c.c."], "ragionamento": "Il fornitore ha riconosciuto i vizi, quindi niente decadenza.",
         "effetto": "favorevole"}, *SHORT["collegamenti"][:1]],
        "strategie": [], "norme": [{"norma": "art. 9999 c.c.", "collegamento": "Una norma che la libreria non ha.",
                                    "pertinenza": "piena"}, *SHORT["norme"][:1]]}
    library, _, pages = case_pages(tmp_path)
    full = analysis.expand_analysis(invented, pages, PROMPT, library)
    assert full["collegamenti"][0]["elementi"][0] == {"tipo": "fatto", "doc": 0, "pagina": 0,
                                                      "testo": "Il fornitore ha riconosciuto i vizi per iscritto"}
    props = analysis.validate_analysis(full, pages, PROMPT, library)
    assert [link["id"] for link in props["links"]] == ["C2"]  # the second is C2: the numbers follow what was written
    assert "Collegamento 1: elementi non trovati negli atti" in props["dropped"]
    assert [row["ref"] for row in props["norms"]] == ["art. 1495 c.c."]


def test_the_code_finds_each_quote_where_the_case_file_has_it(tmp_path: Path) -> None:
    library, _, pages = case_pages(tmp_path)
    full = analysis.expand_analysis(SHORT, pages, PROMPT, library)
    found = [(e["doc"], e["pagina"]) for e in full["collegamenti"][0]["elementi"] if e["tipo"] == "fatto"]
    assert found == [(1, 1), (2, 1), (3, 1)]
    # A passage the lawyer's request repeats is found in the case file first; one only the request has, in the request.
    pasted = analysis.expand_analysis(SHORT, pages, f"{PROMPT} Il cliente ha firmato per ricevuta. Beta paga a rate.",
                                      library)
    assert [(e["doc"], e["pagina"]) for e in pasted["collegamenti"][1]["elementi"]] == [(2, 1), (2, 1)]
    lone = analysis.expand_analysis({"collegamenti": [{"fatti": ["Beta paga a rate"]}]}, pages,
                                    f"{PROMPT} Beta paga a rate.", library)
    assert lone["collegamenti"][0]["elementi"] == [{"tipo": "fatto", "doc": 0, "pagina": 0, "testo": "Beta paga a rate"}]
    assert [link["id"] for link in full["collegamenti"]] == ["C1", "C2", "C3"]
    assert full["collegamenti"][0]["elementi"][-1] == {"tipo": "norma", "doc": 0, "pagina": 0, "testo": "art. 1495 c.c."}
    # Every field the checks read is there, and the norms carry what the library says.
    full_keys = set(analysis.analysis_schema()["properties"]["collegamenti"]["items"]["properties"])
    assert all(set(link) == full_keys for link in full["collegamenti"])
    assert all(set(n) >= {"norma", "sintesi", "collegamento", "pertinenza"} for n in full["norme"])


def test_an_analysis_on_the_short_schema_is_about_a_fifth_shorter(tmp_path: Path) -> None:
    assert conforms(FULL, analysis.analysis_schema()) and conforms(SHORT, analysis.analysis_schema(True))
    assert not conforms(FULL, analysis.analysis_schema(True))
    old, new = (len(json.dumps(d, ensure_ascii=False)) for d in (FULL, SHORT))
    print(f"analysis: {old} -> {new} characters, {old / CHARS_PER_TOKEN:.0f} -> {new / CHARS_PER_TOKEN:.0f} tokens, "
          f"{old / CHARS_PER_TOKEN / 28.6:.0f} s -> {new / CHARS_PER_TOKEN / 28.6:.0f} s at 28.6 tok/s")
    assert new < old * 0.8


def test_the_switch_is_one_of_the_rfc046_switches_and_off_by_default() -> None:
    assert RFC046_FLAGS["SHORT_ANALYSIS"] == "short_analysis"
    assert Settings.__dataclass_fields__["short_analysis"].default is False
