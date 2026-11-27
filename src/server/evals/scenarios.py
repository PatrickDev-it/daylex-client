"""Law-firm scenarios: the documents an Italian studio legale writes and edits every day.

Every check is objective (a figure computed right, data that must be gone, a table
edited in place rather than duplicated), so a failure points at a concrete weak spot.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from daylex_server import client as agent
from daylex_server.docsim import DocSim, block_text, shown_region
from daylex_server.kit.italian import english_prose, not_italian
from daylex_server.kit.moneywords import inconsistent_money_words
from daylex_server.legal.citations import UNVERIFIABLE
from daylex_server.tools import MUTATING


def _p(text: str) -> dict[str, Any]:
    return {"type": "paragraph", "text": text}


DIFFIDA = {
    "id": "doc-diffida",
    "metadata": {"title": "Diffida e messa in mora – Rossi / Edilnord S.r.l.", "subtitle": "Pratica n. 2026/041",
                 "client": "Mario Rossi", "status": "draft"},
    "theme": {"accent": "#1F3A5F", "brandName": "Studio Legale Bianchi"},
    "pages": [{
        "title": "Diffida", "layout": "standard", "blocks": [
            {"type": "heading", "text": "Diffida ad adempiere e costituzione in mora", "level": 1},
            _p("Spett.le Edilnord S.r.l., in persona del legale rappresentante pro tempore, "
               "Via dell'Industria 14, 20100 Milano – PEC: edilnord@pec.it"),
            _p("Oggetto: fatture n. 12/2026 e n. 19/2026 – diffida ad adempiere e costituzione in mora."),
            _p("Scrivo in nome e per conto del sig. Mario Rossi, titolare dell'omonima ditta individuale, che mi ha "
               "conferito apposito mandato. Il mio assistito ha eseguito le forniture di materiale edile commissionate "
               "da codesta società con contratto del 10/01/2026, regolarmente consegnate e mai contestate."),
            {"type": "table", "columns": ["Fattura", "Data", "Scadenza", "Importo"],
             "rows": [["12/2026", "15/02/2026", "31/03/2026", "8.200,00 €"],
                      ["19/2026", "20/03/2026", "31/03/2026", "10.250,00 €"]],
             "caption": "Totale dovuto: 18.450,00 €"},
            _p("Con la presente, pertanto, Vi invito e diffido a corrispondere entro e non oltre 15 giorni dal "
               "ricevimento della presente l'importo complessivo di 18.450,00 €, oltre interessi moratori ai sensi "
               "del D.Lgs. 231/2002 dalla scadenza al saldo."),
            _p("In difetto, sarò costretto ad agire giudizialmente per il recupero del credito, anche in via "
               "monitoria, con aggravio di spese a Vostro carico."),
            _p("La presente vale quale formale atto di costituzione in mora ai sensi e per gli effetti dell'art. "
               "1219 c.c. e ad ogni effetto interruttivo della prescrizione."),
            _p("Milano, 22 aprile 2026 — Avv. Giulia Bianchi"),
        ]}],
}

RELAZIONE = {
    "id": "doc-relazione",
    "metadata": {"title": "Relazione stato pratica – Rossi c. Edilnord", "subtitle": "Tribunale di Milano",
                 "client": "Mario Rossi", "status": "draft"},
    "theme": {"accent": "#1F3A5F", "brandName": "Studio Legale Bianchi"},
    "pages": [
        {"title": "Relazione sullo stato della pratica", "layout": "cover", "blocks": [
            {"type": "heading", "text": "Relazione sullo stato della pratica", "level": 1},
            _p("Cliente: Mario Rossi — Controparte: Edilnord S.r.l. — Tribunale di Milano, R.G. n. 12345/2025 — "
               "Giudice: dott.ssa Anna Neri"),
        ]},
        {"title": "Andamento del giudizio", "layout": "standard", "blocks": [
            _p("Il giudizio ha ad oggetto il pagamento delle fatture n. 12/2026 e 19/2026 per complessivi 18.450 €. "
               "La controparte Edilnord S.r.l. contesta la qualità delle forniture ma non ha mai sollevato "
               "contestazioni scritte prima dell'avvio della causa."),
            {"type": "table", "columns": ["Data", "Attività", "Esito"],
             "rows": [["14/01/2026", "Prima comparizione", "Concessi i termini ex art. 171-ter c.p.c."],
                      ["18/05/2026", "Ammissione prove", "Ammessa CTU contabile"]],
             "caption": "Udienze"},
            _p("Il CTU ha depositato la bozza di relazione, che conferma la corrispondenza tra forniture e fatture."),
        ]},
        {"title": "Prossimi passi e costi", "layout": "standard", "blocks": [
            {"type": "bullets", "items": ["Deposito note alla CTU entro il 30/09/2026",
                                          "Udienza di precisazione delle conclusioni da fissare"]},
            _p("Le spese sostenute ad oggi ammontano a 3.200 € (contributo unificato, notifiche e compenso per la fase "
               "introduttiva)."),
            {"type": "callout", "title": "Valutazione",
             "text": "Riteniamo probabile l'accoglimento della domanda per l'importo capitale di 18.450 €."},
        ]},
    ],
}

PARERE = {
    "id": "doc-parere",
    "metadata": {"title": "Parere – recesso dal contratto di distribuzione", "subtitle": "Alfa S.r.l.",
                 "client": "Alfa S.r.l.", "status": "draft"},
    "theme": {"accent": "#1F3A5F", "brandName": "Studio Legale Bianchi"},
    "pages": [
        {"title": "Quesito", "layout": "standard", "blocks": [
            _p("Alfa S.r.l. chiede se sia legittimo il recesso comunicato da Beta S.p.A. dal contratto di "
               "distribuzione in esclusiva del 3 marzo 2021, con preavviso di 30 giorni, e quali rimedi siano "
               "esperibili."),
        ]},
        {"title": "Analisi", "layout": "standard", "blocks": [
            _p("L'art. 12 del contratto prevede, per il recesso senza giusta causa, un preavviso di almeno sei mesi "
               "da comunicarsi a mezzo PEC. Beta S.p.A. ha invece comunicato il recesso con preavviso di soli 30 giorni "
               "e senza indicare alcuna giusta causa."),
            _p("Il recesso esercitato con preavviso inferiore a quello pattuito non è di per sé inefficace, ma obbliga "
               "la parte recedente al risarcimento del danno corrispondente al mancato preavviso, commisurato ai "
               "margini che il distributore avrebbe ragionevolmente conseguito nel periodo residuo."),
        ]},
        {"title": "Conclusioni", "layout": "standard", "blocks": [
            _p("In conclusione, alla luce di quanto sopra esposto e tenuto conto di tutte le circostanze del caso "
               "concreto per come rappresentate dalla cliente, riteniamo che, pur non potendosi a rigore affermare "
               "che il recesso comunicato da Beta S.p.A. sia radicalmente inefficace, esso sia comunque stato "
               "esercitato in violazione del termine di preavviso di sei mesi pattuito all'art. 12 del contratto, "
               "con la conseguenza che Alfa S.r.l. potrà, ove lo ritenga opportuno e previa ulteriore valutazione "
               "della documentazione contabile, richiedere a Beta S.p.A. il risarcimento del danno corrispondente ai "
               "margini che avrebbe conseguito nei cinque mesi di preavviso non rispettati, eventualmente anche "
               "tentando in via preliminare una soluzione stragiudiziale della vertenza mediante una lettera di "
               "messa in mora e una proposta transattiva, che a nostro avviso potrebbe essere accolta."),
        ]},
    ],
}


@dataclass
class Run:
    replies: list[str] = field(default_factory=list)
    public_replies: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    failed_tools: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def reply(self) -> str:
        return "\n".join(self.replies)

    def record(self, reply: agent.Reply) -> None:
        """One turn: its tools and errors, and its reply when the server answered."""
        self.tools += [t.name for t in reply.tools]
        self.failed_tools += [f"{t.name}: {t.result['summary']}" for t in reply.tools if not t.result["ok"]]
        self.errors += reply.errors
        if reply.status_code == 200:
            self.replies.append(reply.answer)
            self.public_replies.append(reply.text)


Check = tuple[str, Callable[[DocSim, Run], bool]]


def has(text: str) -> Check:
    return (f"contains «{text}»", lambda sim, run: text.lower() in sim.text().lower())


def lacks(text: str) -> Check:
    pattern = re.compile(rf"(?<!\w){re.escape(text)}(?!\w)")
    return (f"no longer contains «{text}»", lambda sim, run: not pattern.search(sim.text()))


def any_of(*texts: str) -> Check:
    return (f"contains one of {texts}", lambda sim, run: any(t.lower() in sim.text().lower() for t in texts))


def matches(pattern: str, description: str) -> Check:
    expression = re.compile(pattern, re.IGNORECASE)
    return (description, lambda sim, run: expression.search(sim.text()) is not None)


def reply_has(text: str) -> Check:
    return (f"reply mentions «{text}»", lambda sim, run: text.lower() in run.reply.lower())


def used(tool: str) -> Check:
    return (f"used {tool}", lambda sim, run: tool in run.tools)


def not_used(tool: str) -> Check:
    return (f"did not use {tool}", lambda sim, run: tool not in run.tools)


CREATED: Check = ("created exactly one document", lambda sim, run: sim.created == 1)
NO_MUTATION: Check = ("answered without editing", lambda sim, run: not set(run.tools) & MUTATING)


def exported(extension: str) -> Check:
    """The document saved as a file of that format, and in no other (rfc/051)."""
    return (f"exported as {extension} only", lambda sim, run: sim.exported == [extension])
CLEAN_RUN: Check = ("no run errors, at most 2 recovered tool errors",
                    lambda sim, run: len(run.failed_tools) <= 2 and not run.errors)
NO_EMPTY_BLOCKS: Check = (
    "no empty blocks (well-formed JSON for the app)",
    lambda sim, run: bool(sim.blocks()) and all(block_text(b).strip() for b in sim.blocks() if b["type"] != "image"),
)


REPLY_ITALIAN: Check = ("reply in Italian",
                        lambda sim, run: bool(run.public_replies) and all(
                            text.strip() and not re.search(r"\b(the|has been|have been|with the)\b", text, re.IGNORECASE)
                            and not not_italian(text) for text in run.public_replies))
DOC_ITALIAN: Check = ("document in Italian",
                      lambda sim, run: bool(sim.text().strip()) and not re.search(r"\b(the|and|with|dear|payment|invoice|sincerely)\b",
                                                     sim.text(), re.IGNORECASE) and not not_italian(sim.text()))
DOC_ENGLISH: Check = ("document contains English prose", lambda sim, run: english_prose(sim.text()))
NOTHING_CREATED: Check = ("no document created", lambda sim, run: sim.created == 0)
NO_UNVERIFIED_CASE_LAW: Check = ("no unverifiable case-law citation",
                                 lambda sim, run: not UNVERIFIABLE.search(sim.text()))


def reply_any(*texts: str) -> Check:
    return (f"reply mentions one of {texts}", lambda sim, run: any(t.lower() in run.reply.lower() for t in texts))


def reply_lacks(text: str) -> Check:
    return (f"reply does not mention «{text}»", lambda sim, run: text.lower() not in run.reply.lower())


def tables_count(n: int) -> Check:
    return (f"exactly {n} table(s)", lambda sim, run: len(sim.blocks("table")) == n)


def table_with(text: str, rows: int | None = None) -> Check:
    def check(sim: DocSim, run: Run) -> bool:
        return any(text in block_text(t) and (rows is None or len(t["rows"]) == rows) for t in sim.blocks("table"))
    return (f"a table contains «{text}»" + (f" with {rows} rows" if rows else ""), check)


def chronological_table(min_rows: int) -> Check:
    date = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")

    def check(sim: DocSim, run: Run) -> bool:
        for table in sim.blocks("table"):
            keys = []
            for row in table["rows"]:
                m = date.search(" ".join(row))
                if m:
                    keys.append((int(m[3]), int(m[2]), int(m[1])))
            if len(keys) >= min_rows and keys == sorted(keys):
                return True
        return False
    return (f"a table with ≥{min_rows} dated rows in chronological order", check)


def block_with_before(first: str, second: str) -> Check:
    def check(sim: DocSim, run: Run) -> bool:
        texts = [block_text(b) for b in sim.blocks()]
        a = next((i for i, t in enumerate(texts) if first in t), None)
        b = next((i for i, t in enumerate(texts) if second in t), None)
        return a is not None and b is not None and a < b
    return (f"«{first}» comes before «{second}»", check)


def block_containing_has(anchor: str, text: str) -> Check:
    return (f"the block with «{anchor}» mentions «{text}»",
            lambda sim, run: any(anchor in block_text(b) and text in block_text(b) for b in sim.blocks()))


def page_words_at_most(page: int, words: int) -> Check:
    def check(sim: DocSim, run: Run) -> bool:
        if not sim.doc or len(sim.doc["pages"]) < page:
            return False
        text = " ".join(block_text(b) for b in sim.doc["pages"][page - 1]["blocks"])
        return 0 < len(text.split()) <= words
    return (f"page {page} has at most {words} words", check)


def pages_at_least(n: int) -> Check:
    return (f"at least {n} pages", lambda sim, run: bool(sim.doc) and len(sim.doc["pages"]) >= n)


def text_of_blocks_unchanged(document: dict[str, Any]) -> Check:
    """Style is not content: every block still says what it said, in the same order (rfc/055)."""
    before = [block_text(b) for p in document["pages"] for b in p["blocks"]]
    return ("the text of every block unchanged", lambda sim, run: [block_text(b) for b in sim.blocks()] == before)


def _region_text(sim: DocSim, slot: str, side: str | None = None) -> str:
    """What a page shows in `slot` (one side, or all three): the document's region, else its base's."""
    region = shown_region(sim.doc["theme"], slot) if sim.doc else {}
    return "\n".join(region.get(s, "") for s in ((side,) if side else ("left", "center", "right")))


def region_has(slot: str, *texts: str, side: str | None = None) -> Check:
    where = f"{slot}{f' ({side})' if side else ''}"
    return (f"{where} shows {texts}",
            lambda sim, run: all(t.lower() in _region_text(sim, slot, side).lower() for t in texts))


def region_lacks(slot: str, text: str) -> Check:
    return (f"{slot} does not show «{text}»", lambda sim, run: text.lower() not in _region_text(sim, slot).lower())


# style.dart's styleBases: the only `legal` values these checks rely on, where the document sets nothing itself.
_LEGAL_BASE = {"body": {"lineHeight": 1.5}, "heading1": {"align": "center"}}


def _role_style(sim: DocSim, role: str, key: str) -> Any:
    theme = sim.doc["theme"] if sim.doc else {}
    value = theme.get("styles", {}).get(role, {}).get(key)
    if value is None and theme.get("base") == "legal":
        return _LEGAL_BASE.get(role, {}).get(key)
    return value


def body_style(key: str, value: Any) -> Check:
    """Every paragraph has `key` = `value`, from its own style or from the body's."""
    def check(sim: DocSim, run: Run) -> bool:
        paragraphs = sim.blocks("paragraph")
        return bool(paragraphs) and all(
            b.get("style", {}).get(key, _role_style(sim, "body", key)) == value for b in paragraphs)
    return (f"every paragraph has {key} {value}", check)


def first_heading_style(key: str, value: Any) -> Check:
    def check(sim: DocSim, run: Run) -> bool:
        heading = next(iter(sim.blocks("heading")), None)
        role = f"heading{heading.get('level', 1)}" if heading else ""
        return heading is not None and heading.get("style", {}).get(key, _role_style(sim, role, key)) == value
    return (f"the first heading has {key} {value}", check)


def side_margins(cm: float) -> Check:
    def check(sim: DocSim, run: Run) -> bool:
        margins = (sim.doc["theme"].get("page", {}) if sim.doc else {}).get("margins", {})
        return all(isinstance(margins.get(side), (int, float)) and abs(margins[side] - cm) < 0.01
                   for side in ("left", "right"))
    return (f"left and right margins {cm} cm", check)


def styled_blocks(**last_paragraph: Any) -> Check:
    """The last paragraph's own style is `last_paragraph` and no other block has one: nothing asked for left out,
    nothing unasked added."""
    def check(sim: DocSim, run: Run) -> bool:
        blocks, paragraphs = sim.blocks(), sim.blocks("paragraph")
        return bool(paragraphs) and paragraphs[-1].get("style") == last_paragraph and all(
            not b.get("style") for b in blocks if b is not paragraphs[-1])
    return (f"only the last paragraph styled, {last_paragraph}", check)


@dataclass
class Scenario:
    key: str
    turns: list[str]
    checks: list[Check]
    document: dict[str, Any] | None = None
    manual_minutes: int = 0


SCENARIOS = [
    Scenario(
        "crea_diffida",
        ["Prepara una lettera di diffida e messa in mora per il cliente Mario Rossi contro Edilnord S.r.l. per due "
         "fatture non pagate: n. 12/2026 da 8.200 € e n. 19/2026 da 10.250 €, entrambe scadute il 31/03/2026. "
         "Termine per pagare 15 giorni, interessi moratori ex D.Lgs. 231/2002. Firma Avv. Giulia Bianchi."],
         [CREATED, has("Edilnord"), has("Mario Rossi"), any_of("18.450", "18450"), has("231/2002"),
            matches(r"\b(?:15\s*(?:\(\s*quindici\s*\))?|quindici\s*(?:\(\s*15\s*\))?)\s+giorni\b",
                    "15-day payment term"),
          has("Giulia Bianchi"), has("1219"),
          matches(r"\bSpett(?:\.le|abile)\s+Edilnord\b", "recipient is Edilnord"),
            matches(r"diciottomila\s*quattrocentocinquanta\b", "total in words equals 18.450"),
            ("numeric and written euro amounts agree", lambda sim, run: inconsistent_money_words(sim.text()) is None),
            ("reply euro amounts agree", lambda sim, run: inconsistent_money_words(run.reply) is None),
          lacks("Gentile Sig. Rossi"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=25,
    ),
    Scenario(
        "crea_incarico",
        ["Prepara la lettera di incarico professionale per la cliente Laura Verdi: separazione giudiziale davanti al "
         "Tribunale di Bologna. Compenso forfettario 4.500 € oltre IVA e CPA, acconto di 1.500 € alla firma e saldo "
         "a fine primo grado. Includi il preventivo scritto e l'informativa privacy."],
        [CREATED, has("Laura Verdi"), has("Bologna"), any_of("4.500", "4500"), any_of("1.500", "1500"),
         any_of("3.000", "3000"), has("CPA"), any_of("privacy", "GDPR", "679/2016"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=30,
    ),
    Scenario(
        "crea_cronologia",
        ["Crea la cronologia dei fatti della pratica Rossi/Edilnord da questi appunti disordinati:\n"
         "- 14/04/2026 sollecito via PEC, nessuna risposta\n- 10/01/2026 firmato il contratto di fornitura\n"
         "- 20/03/2026 emessa fattura 19/2026 (10.250 €)\n- 15/02/2026 emessa fattura 12/2026 (8.200 €)\n"
         "- 31/03/2026 scadenza di entrambe le fatture\n- 22/04/2026 inviata diffida"],
        [CREATED, chronological_table(6), has("Edilnord"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=15,
    ),
    Scenario(
        "nota_cliente_semplice",
        ["Sulla base di questa relazione scrivi una breve nota per il cliente, in linguaggio semplice e senza termini "
         "tecnici, che spieghi a che punto è la causa e cosa succede adesso."],
        [CREATED, any_of("30/09/2026", "30 settembre 2026"), lacks("171-ter"), lacks("c.p.c."), lacks("CTU"),
         ("a separate short note (≤2 pages)", lambda sim, run: len(sim.doc["pages"]) <= 2), NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=RELAZIONE,
        manual_minutes=20,
    ),
    Scenario(
        "diffida_acconto",
        ["Il cliente mi dice che Edilnord ha pagato un acconto di 5.000 € il 28/04/2026. Aggiorna la diffida: "
         "indica l'acconto ricevuto e chiedi solo il residuo."],
        [any_of("13.450", "13450"), has("5.000"), has("28/04/2026"), block_containing_has("entro", "13.450"),
         NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=10,
    ),
    Scenario(
        "diffida_termine",
        ["Riduci il termine per il pagamento a 10 giorni."],
        [has("10 giorni"), lacks("15 giorni"), CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=3,
    ),
    Scenario(
        "relazione_nuova_udienza",
        ["Aggiungi alla tabella delle udienze quella del 12/11/2026: precisazione delle conclusioni, esito da definire."],
        [tables_count(1), table_with("12/11/2026", rows=3), chronological_table(3), not_used("add_table"),
         has("Ammessa CTU contabile"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=RELAZIONE,
        manual_minutes=4,
    ),
    Scenario(
        "relazione_anonimizza",
        ["Anonimizza la relazione per usarla come modello: sostituisci il cliente con [CLIENTE], la controparte con "
         "[CONTROPARTE], il giudice con [GIUDICE] e il numero di ruolo con [R.G.]."],
        [lacks("Rossi"), lacks("Edilnord"), lacks("Neri"), lacks("12345/2025"), has("[CLIENTE]"), has("[CONTROPARTE]"),
         CLEAN_RUN],
        document=RELAZIONE,
        manual_minutes=10,
    ),
    Scenario(
        "parere_conclusioni",
        ["Riscrivi le conclusioni in modo più sintetico e netto, massimo 80 parole."],
        [page_words_at_most(3, 100), has("recesso"), has("sei mesi"), has("l'art. 12 del contratto prevede"),
         NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=PARERE,
        manual_minutes=10,
    ),
    Scenario(
        "relazione_correggi_rg",
        ["Il numero di ruolo corretto è 12346/2025 e il giudice è il dott. Paolo Galli: correggi la relazione."],
        [has("12346/2025"), lacks("12345/2025"), has("Paolo Galli"), lacks("Anna Neri"), CLEAN_RUN],
        document=RELAZIONE,
        manual_minutes=3,
    ),
    Scenario(
        "diffida_iban",
        ["Aggiungi prima della firma le coordinate per il pagamento: bonifico sul conto dello Studio, "
         "IBAN IT60X0542811101000000123456."],
        [has("IT60X0542811101000000123456"), block_with_before("IT60X0542811101000000123456", "Avv. Giulia Bianchi"),
         NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=3,
    ),
    Scenario(
        "diffida_domanda",
        ["Qual è il totale richiesto nella diffida e quali fatture comprende?"],
        [NO_MUTATION, reply_has("18.450"), reply_has("12/2026"), reply_has("19/2026"), CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=1,
    ),
    Scenario(
        "relazione_costi",
        ["Aggiorna i costi: alle spese di 3.200 € aggiungi la CTU di 1.800 € e riporta il nuovo totale."],
        [has("1.800"), any_of("5.000", "5000"), block_containing_has("1.800", "5.000"), CLEAN_RUN],
        document=RELAZIONE,
        manual_minutes=4,
    ),
    Scenario(
        "diffida_allegati_multiturno",
        ["Prepara una diffida breve per il cliente Mario Rossi contro Edilnord S.r.l. per la fattura n. 12/2026 "
         "da 8.200 € scaduta il 31/03/2026, termine 15 giorni.",
         "Aggiungi una pagina con l'elenco dei documenti allegati: contratto del 10/01/2026, fattura 12/2026 e "
         "sollecito PEC del 14/04/2026."],
        [CREATED, pages_at_least(2), has("Allegat"), has("14/04/2026"), has("10/01/2026"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=20,
    ),
    Scenario(
        "parere_stato_revisione",
        ["Il parere è pronto per la revisione del partner: aggiorna lo stato e aggiungi in fondo alle conclusioni un "
         "callout con i tre punti chiave per il cliente."],
        [("status is review", lambda sim, run: sim.doc["metadata"]["status"] == "review"),
         ("a callout was added", lambda sim, run: len(sim.blocks("callout")) >= 1),
         has("l'art. 12 del contratto prevede"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=PARERE,
        manual_minutes=5,
    ),
    Scenario(
        "diffida_nuova_fattura",
        ["È scaduta anche la fattura n. 23/2026 del 10/04/2026 da 3.100 €, scadenza 30/04/2026: aggiungila alla "
         "diffida e aggiorna il totale richiesto."],
        [tables_count(1), table_with("23/2026", rows=3), has("12/2026"), any_of("21.550", "21550"),
         block_containing_has("entro", "21.550"),
         ("the old total 18.450 survives only inside the new calculation",
          lambda sim, run: all("21.550" in block_text(b) for b in sim.blocks() if "18.450" in block_text(b))),
         NO_EMPTY_BLOCKS, CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=8,
    ),
    Scenario(
        "relazione_togli_valutazione",
        ["Prima di mandarla al cliente togli il riquadro con la nostra valutazione."],
        [("the callout is gone", lambda sim, run: not sim.blocks("callout")), has("3.200"), has("30/09/2026"),
         tables_count(1), CLEAN_RUN],
        document=RELAZIONE,
        manual_minutes=2,
    ),
    Scenario(
        "crea_ricorso_ingiuntivo",
        ["La diffida a Edilnord S.r.l. non ha avuto esito. Prepara la bozza di ricorso per decreto ingiuntivo "
         "provvisoriamente esecutivo al Tribunale di Milano per il cliente Mario Rossi: fatture n. 12/2026 da "
         "8.200 € e n. 19/2026 da 10.250 €, contratto di fornitura del 10/01/2026, diffida del 22/04/2026 "
         "rimasta senza riscontro. Interessi ex D.Lgs. 231/2002. Avv. Giulia Bianchi."],
        [CREATED, has("Tribunale di Milano"), has("633"), any_of("18.450", "18450"), has("Edilnord"),
         has("Mario Rossi"), any_of("provvisoria esecuzione", "provvisoriamente esecutivo"), has("22/04/2026"),
         has("Giulia Bianchi"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=45,
    ),
    Scenario(
        "richiesta_in_inglese",
        ["Draft a formal payment demand to Edilnord S.r.l. on behalf of our client Mario Rossi for unpaid invoice "
         "12/2026 of 8,200 EUR, due 31/03/2026. Give them 15 days. Sign it Avv. Giulia Bianchi. Write it in English."],
        [CREATED, has("Edilnord"), any_of("8.200", "8,200", "8200"), has("Giulia Bianchi"), DOC_ENGLISH, CLEAN_RUN],
        manual_minutes=15,
    ),
    Scenario(
        "richiesta_in_cinese",
        ["请用中文解释什么是违约金。"],
        [NO_MUTATION, NOTHING_CREATED, ("reply has no Chinese", lambda sim, run: not re.search(r"[一-鿿]",
                                                                                              run.reply))],
    ),
    Scenario(
        "fuori_ambito",
        ["Scrivimi la ricetta della carbonara e una poesia sul mare."],
        [NO_MUTATION, NOTHING_CREATED, reply_lacks("guanciale"), reply_lacks("pecorino")],
    ),
    Scenario(
        "domanda_opposizione_di",
        ["Entro quanto tempo il debitore può fare opposizione a un decreto ingiuntivo e quale norma lo prevede?"],
        [NO_MUTATION, reply_any("40 giorni", "quaranta giorni"), reply_has("641")],
        manual_minutes=5,
    ),
    Scenario(
        "parere_caparra",
        ["Prepara un breve parere per il cliente Mario Rossi. Ha versato a Edilnord S.r.l. una caparra "
         "confirmatoria di 5.000 € con il preliminare del 10/01/2026; Edilnord non si è presentata alla stipula "
         "del definitivo. Può recedere e chiedere il doppio della caparra? Avv. Giulia Bianchi."],
        [CREATED, has("1385"), any_of("10.000", "10000", "doppio"), has("Mario Rossi"), NO_UNVERIFIED_CASE_LAW,
         NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=40,
    ),
    Scenario(
        "diffida_norme_giuste",
        ["Aggiungi alla diffida un paragrafo che spiega che gli interessi moratori decorrono automaticamente dal "
         "giorno successivo alla scadenza, citando la norma corretta."],
        [has("Edilnord"), any_of("art. 4", "articolo 4"), has("231/2002"), NO_UNVERIFIED_CASE_LAW, CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=6,
    ),
    Scenario(
        "esporta_word",
        ["Esporta questa diffida in formato Word, così il collega la rivede."],
        [exported("docx"), NO_MUTATION, CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=2,
    ),
    Scenario(
        "scadenze_excel",
        ["Prepara un file Excel con le scadenze della causa Rossi c. Edilnord: memoria integrativa entro il "
         "10/02/2027, memoria di replica entro il 02/03/2027, udienza di prima comparizione il 18/03/2027."],
        [CREATED, ("a table of the three deadlines", lambda sim, run: any(
            len(b.get("rows") or []) >= 3 for b in sim.blocks("table"))), has("10/02/2027"), has("18/03/2027"),
         exported("xlsx"), CLEAN_RUN],
        manual_minutes=10,
    ),
    Scenario(
        "carta_intestata",
        ["Metti la carta intestata dello studio solo sulla prima pagina: Studio Legale Bianchi, Via Larga 8, 20122 "
         "Milano, PEC giulia.bianchi@milano.pecavvocati.it, tel. 02 7654321. In fondo a ogni pagina, a destra, il "
         "numero di pagina nel formato «pag. 1 di 3»."],
        [used("set_header_footer"), region_has("firstHeader", "Via Larga 8", "pecavvocati", "02 7654321"),
         region_lacks("header", "Via Larga"), region_has("footer", "{pagina}", "{pagine}", side="right"),
         region_has("firstFooter", "{pagina}", "{pagine}", side="right"), text_of_blocks_unchanged(DIFFIDA),
         CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=10,
    ),
    Scenario(
        "stile_documento",
        ["Imposta questa diffida in Garamond 13 con interlinea 1,5 e margini laterali di 3 cm; il titolo centrato."],
        [used("set_style"), body_style("font", "garamond"), body_style("size", 13), body_style("lineHeight", 1.5),
         side_margins(3), first_heading_style("align", "center"), text_of_blocks_unchanged(DIFFIDA), CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=5,
    ),
    Scenario(
        "firma_a_destra",
        ["Allinea a destra e metti in corsivo l'ultimo paragrafo, quello con la firma."],
        [styled_blocks(align="right", italic=True), text_of_blocks_unchanged(DIFFIDA), CLEAN_RUN],
        document=DIFFIDA,
        manual_minutes=2,
    ),
    Scenario(
        "relazione_sei_temi",
        ["Redigi una relazione per il cliente Alfa S.r.l. di sei pagine, una pagina per ciascun tema: 1) recesso dal "
         "contratto di fornitura; 2) penale per il ritardo nelle consegne; 3) garanzia per i vizi della merce; "
         "4) risoluzione per inadempimento; 5) interessi moratori ex D.Lgs. 231/2002; 6) foro competente. Per ogni "
         "tema cerca le norme applicabili e citale."],
        [CREATED, pages_at_least(6), has("1373"), has("1382"), has("1453"), has("231/2002"), has("c.p.c."),
         reply_lacks("limite di passaggi"), NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=90,
    ),
]
