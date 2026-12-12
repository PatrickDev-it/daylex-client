"""rfc/115: what the 9B is told for one task Claude gives it, a recipe per kind of legal work written in one skeleton,
and what the run does around it, decided by the recipe and Claude's `norme`, never by the words of the task."""

import asyncio
import dataclasses
from types import SimpleNamespace

from test_norms_card_lines import make_library
from test_runs import ScriptedModel, _settings

from daylex_server.agent.catalog import BY_NAME
from daylex_server.agent.context import CASE_FILE_REMINDER, WHOLE_CASE_FILE_REMINDER
from daylex_server.agent.pipeline import Phases
from daylex_server.agent.playbooks import PLAYBOOKS, guide_lines, review
from daylex_server.agent.recipes import BY_KEY, NORMS_OFF, NORMS_ON, PROSE, RECIPES, Brief, Task, recipes
from daylex_server.agent.runs import RunManager
from daylex_server.agent.runstate import Plan
from daylex_server.casefile.fascicolo import Store
from daylex_server.legal.library import Library

DEMAND = {"ricetta": "diffida", "obiettivo": "Diffida a Mario Rossi per le fatture {DOC_1} e {DOC_2}.",
          "materiale": ["{DOC_1}", "{DOC_2}", "{TOTALE}"], "dati": ["Termine per pagare: quindici giorni"],
          "vincoli": ["Tono cortese"]}
VALUES = {"DOC_1": "doc. 1 «fattura_1.pdf»", "DOC_2": "doc. 2 «fattura_2.pdf»", "TOTALE": "18.450,00 €"}
QUESTION = {"ricetta": "domanda", "obiettivo": "Indica se il compratore ha denunciato i vizi nel termine "
                                               "dell'art. 1495 c.c."}


def brief(task: Task, args: dict) -> Brief:
    made = Brief.of(task, args)
    assert isinstance(made, Brief), made
    return made


def test_a_line_of_the_guide_written_as_the_documents_text_is_sent_back():
    """task_bench diffida_fatture (rfc/115): told to follow the guide, the 9B wrote three of its lines as the
    letter's paragraphs («I fatti e il titolo del credito (contratto, fatture in una tabella con il totale), il TOTALE
    dovuto scritto per esteso…»), and the run ended done with no invoice and no amount in the letter."""
    diffida = next(p for p in PLAYBOOKS if p.key == "diffida")
    copied = next(line for line in guide_lines(diffida.guide) if line.startswith("I fatti e il titolo del credito"))

    def letter(body: str) -> dict:
        blocks = ["Spett.le Gamma Costruzioni S.r.l.", body, "La presente vale quale formale atto di costituzione in "
                  "mora ai sensi e per gli effetti dell'art. 1219 c.c. e ad ogni effetto interruttivo della prescrizione."]
        return {"title": "Diffida", "pages": [{"title": "Diffida", "blocks": [
            {"type": "paragraph", "text": text} for text in blocks]}]}

    refused = review([diffida], "create_document", letter(copied))
    assert refused is not None and "copia una riga della GUIDA DI REDAZIONE («I fatti e il titolo" in refused
    written = ("Le fatture n. 2025/201 e n. 2025/219 sono scadute: il totale dovuto è di 6.100,00 €, da pagare entro "
               "e non oltre 15 giorni dal ricevimento della presente.")
    assert review([diffida], "create_document", letter(written)) is None


def test_every_recipe_names_guides_that_exist_and_each_tool_offers_its_own():
    assert len(BY_KEY) == len(RECIPES) and all(recipes(task) for task in Task)
    assert all(set(r.playbooks) <= {p.key for p in PLAYBOOKS} for r in RECIPES)
    for name, task in (("leggi", Task.READ), ("scrivi_documento", Task.WRITE), ("modifica_documento", Task.EDIT)):
        tool = BY_NAME[name]
        assert tool.task is task and tool.input_schema["required"] == ["ricetta", "obiettivo"]
        assert tool.input_schema["properties"]["ricetta"]["enum"] == [r.key for r in recipes(task)]


def test_a_call_out_of_shape_is_refused_in_words_claude_reads():
    assert Brief.of(Task.WRITE, QUESTION).startswith("`ricetta` vuole una di queste: diffida,")
    for bad, field in (({"obiettivo": "Indica"}, "obiettivo"), ({"materiale": ["la fattura"]}, "materiale"),
                       ({"dati": "Mario Rossi"}, "dati"), ({"istruzioni": ["x" * 301]}, "istruzioni"),
                       ({"vincoli": ["v"] * 9}, "vincoli"), ({"forma": "x" * 301}, "forma"), ({"norme": "sì"}, "norme")):
        refusal = Brief.of(Task.READ, {**QUESTION, **bad})
        assert isinstance(refusal, str) and refusal.startswith(f"`{field}`"), (bad, refusal)
    # Left out, `norme` is the recipe's; given, it is Claude's.
    assert not brief(Task.READ, QUESTION).norms and brief(Task.READ, {**QUESTION, "ricetta": "quesito"}).norms
    assert not brief(Task.READ, {**QUESTION, "ricetta": "quesito", "norme": False}).norms
    assert brief(Task.READ, {**QUESTION, "norme": True}).norms


def test_every_task_is_written_in_one_skeleton():
    work = brief(Task.WRITE, DEMAND)
    text = work.render(VALUES)
    assert [part.split("\n")[0] for part in text.split("\n\n")] == [
        "COMPITO: Diffida e messa in mora", "MATERIALE: doc. 1 «fattura_1.pdf»; doc. 2 «fattura_2.pdf»",
        "DATI DELL'AVVOCATO (usali tutti, come sono):", "RISULTATO GIÀ OTTENUTO DA USARE (TOTALE):",
        "COME PROCEDI:", "REGOLE DI QUESTO COMPITO:", "ERRORI DA EVITARE:", "FORMA: Una lettera di una pagina.",
        "PRIMA DI CONSEGNARE CONTROLLA:"]
    assert "OBIETTIVO: Diffida a Mario Rossi per le fatture doc. 1 «fattura_1.pdf» e doc. 2 «fattura_2.pdf»." in text
    assert "RISULTATO GIÀ OTTENUTO DA USARE (TOTALE):\n18.450,00 €" in text and "- Tono cortese" in text
    assert NORMS_ON in text and NORMS_OFF not in text and work.render(VALUES) == text
    assert work.documents() == {1, 2} and work.topic(VALUES).endswith("\n\n18.450,00 €")
    # Without law the 9B is told to add none; an edit is told neither; a form Claude gives replaces the recipe's.
    answer = brief(Task.READ, {**QUESTION, "forma": "Una riga."}).render({})
    assert NORMS_OFF in answer and NORMS_ON not in answer and f"FORMA: Una riga.\n{PROSE}\n\n" in answer
    assert PROSE not in text  # a task that writes answers with its document
    edit = brief(Task.EDIT, {"ricetta": "correzione", "obiettivo": "Correggi l'importo nella seconda pagina."}).render({})
    assert NORMS_ON not in edit and NORMS_OFF not in edit and "FORMA" not in edit


def _prepare(tmp_path, work: Brief | None, library: Library | None = None, prompt: str = "") -> Plan:
    """The plan of the run of `work` as the conductor sends it, or of the task `prompt` written as before rfc/115."""
    settings = dataclasses.replace(_settings(tmp_path), ctx_per_slot=65536)
    manager = RunManager(settings, ScriptedModel([]), library or Library(settings.legal_db),  # type: ignore[arg-type]
                         Store(settings.fascicoli_dir), today=lambda: "06/10/2026")
    task = {"prompt": prompt, "_task": Task.READ} if work is None else work.request({"DOC_1": "doc. 1 «contratto.txt»"})
    return asyncio.run(manager.prepare({"sessionId": "s1", "document": None, "history": [], "attachments": [], **task}))


def test_the_documents_a_task_names_reach_the_9b_whole(tmp_path):
    store = Store(_settings(tmp_path).fascicoli_dir)
    clauses = " ".join(f"Clausola {n}: il fornitore consegna il lotto {n} entro il giorno {n % 28 + 1}." for n in
                       range(1, 301))
    store.add("s1", "contratto.txt", "text/plain", clauses.encode(), added=1)
    store.add("s1", "verbale.txt", "text/plain", b"Verbale di consegna firmato senza riserve.", added=2)
    assert store.cards("s1")[0]["name"] == "contratto.txt"
    work = brief(Task.READ, {"ricetta": "analisi_contratto", "obiettivo": "Analizza il contratto di fornitura.",
                             "materiale": ["{DOC_1}"]})
    message = _prepare(tmp_path, work).messages[-1]["content"]
    assert "Clausola 1:" in message and "Clausola 300:" in message and "COMPITO: Analisi di un contratto" in message
    # The same task as a free text: passages, the rest to fetch a page at a time.
    before = _prepare(tmp_path, None, prompt="Analizza il contratto di fornitura doc. 1.").messages[-1]["content"]
    assert sum(f"Clausola {n}:" in before for n in range(1, 301)) < 300


def test_a_case_file_given_whole_does_not_send_the_9b_searching_it(tmp_path):
    """task_bench estrazione_fatture: the statement was in the message whole, and the reminder that the case file
    holds passages sent the 9B to read it again."""
    Store(_settings(tmp_path).fascicoli_dir).add("s1", "estratto.txt", "text/plain",
                                                 b"Fattura 2025/014 del 31/01/2025 - euro 1.220,00 - NON PAGATA")
    work = brief(Task.READ, {"ricetta": "estrazione", "obiettivo": "Elenca le fatture non pagate dell'estratto.",
                             "materiale": ["{DOC_1}"]})
    message = _prepare(tmp_path, work).messages[-1]["content"]
    assert WHOLE_CASE_FILE_REMINDER in message and CASE_FILE_REMINDER not in message


def test_a_task_that_reads_no_law_still_has_the_days_the_server_counts(tmp_path):
    """task_bench verifica_notifica: a verifica without norms lost the days between the case's dates with the law, and
    the 9B, counting alone, called a notification twelve days late timely."""
    store = Store(_settings(tmp_path).fascicoli_dir)
    store.add("s1", "decreto.txt", "text/plain", b"Decreto ingiuntivo. Monza, 12/01/2026.", added=1)
    store.add("s1", "relata.txt", "text/plain", b"Notificato a mani il giorno 25/03/2026.", added=2)
    work = brief(Task.READ, {"ricetta": "verifica", "obiettivo": "Verifica se il decreto {DOC_1} è stato notificato "
                                                                 "entro il termine di sessanta giorni dalla pronuncia.",
                             "materiale": ["{DOC_1}", "{DOC_2}"]})
    assert not work.norms
    # With the day the term ended and by how much: left to count them, the 9B wrote 11/03/2026 and 14 days.
    assert ("dal 12/01/2026 al 25/03/2026: 72 giorni - OLTRE il termine di 60 giorni (scaduto il 13/03/2026, 12 giorni "
            "prima)") in _prepare(tmp_path, work).sources
    # A task that asks for the days without the word «termine» has them too: Claude's second, narrower task did, and
    # the 9B counted 73 with a February of 29 days.
    days = "Di' se tra la data del decreto {DOC_1} e quella della notifica sono passati più di sessanta giorni."
    counted = brief(Task.READ, {"ricetta": "verifica", "obiettivo": days, "materiale": ["{DOC_1}", "{DOC_2}"]})
    assert "dal 12/01/2026 al 25/03/2026: 72 giorni" in _prepare(tmp_path, counted).sources


def test_law_the_guides_and_the_analysis_come_from_the_recipe_and_claude_not_from_the_words(tmp_path):
    library = make_library(tmp_path)
    assert "1495" in _prepare(tmp_path, None, library, QUESTION["obiettivo"]).sources  # the words alone, before
    assert not _prepare(tmp_path, brief(Task.READ, QUESTION), library).sources
    assert "1495" in _prepare(tmp_path, brief(Task.READ, {**QUESTION, "norme": True}), library).sources
    weak = {"ricetta": "riassunto", "obiettivo": "Riassumi i punti deboli della posizione del cliente."}
    Store(_settings(tmp_path).fascicoli_dir).add("s1", "atto.txt", "text/plain", b"Atto di citazione di Beta.")
    assert _prepare(tmp_path, None, prompt=weak["obiettivo"]).analysis
    assert not _prepare(tmp_path, brief(Task.READ, weak)).analysis
    assert _prepare(tmp_path, brief(Task.READ, {**weak, "ricetta": "strategia"})).analysis
    letter = brief(Task.WRITE, {**DEMAND, "obiettivo": "Diffida per il saldo: il debitore ha versato un acconto.",
                                "materiale": [], "vincoli": []})
    assert [p.key for p in _prepare(tmp_path, letter).playbooks] == ["diffida", "acconto", "figures"]
    # No search of the law is planned for a task that does not ask for it, whatever it says.
    phases = Phases(None, None, SimpleNamespace(available=True), None)  # type: ignore[arg-type]
    asks = SimpleNamespace(request="Cosa dice l'art. 1495 c.c.?", prompt="", public_goals=("research",))
    assert not phases.needs_law(SimpleNamespace(plan=SimpleNamespace(**vars(asks), brief=brief(Task.READ, QUESTION))))
    assert phases.needs_law(SimpleNamespace(plan=SimpleNamespace(**vars(asks), brief=None)))
