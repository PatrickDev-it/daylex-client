"""What the document attributes to an attached decision, checked on the decision's own pages.

A citation does not make the sentence before it true. The memo wrote "la Corte esclude la cautela isolata"
with the page where the Court said the opposite, and "risarcimento" for a figure the judgment calls confisca.
After the writing, every sentence that speaks of the decision is read against the pages it cites (or the pages
that share its words): said there, inferable, the writer's thesis, not there, contradicted. The verdicts that
accuse need the passage, found on the page; the same reading names the blocks of the document that contradict
each other. The figures of the decision must carry the nature its matrix gives them - that part needs no model.
"""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any

from ..casefile import outline
from ..casefile.precedents import ATTRIBUTED, plain
from ..kit.amounts import amounts_in, show_amount
from ..kit.dates import MONTH_NAMES
from ..kit.rules import system_note
from ..kit.textmatch import collapse, fold, quote_found, sentences, stems
from .critique import located, numbered

MAX_CLAIMS = 10
SUPPORT_MAX_TOKENS = 2600
SOURCE_CHARS = 16_000  # of the decision's pages in the check
DOCUMENT_CHARS = 9000  # of the document, for the contradictions
SHOWN_CHARS = 220  # of a sentence or a passage, in the report to the lawyer
CURRENT_CHARS = 500  # of a block, in the retry note: what the writer rewrites from
LOOSE_CHARS = 200  # of a sentence whose figure lacks its nature, in the retry note

# "La Corte afferma / esclude / ha ritenuto": the sentence says the decision says it.
_ASSERTS = re.compile(r"(?i)\b(?:afferm|ritien|ritenut|riten|esclud|esclus|stabil|affer|dichiar|rilev|osserv|"
                      r"precis|chiar|sottoline|evidenzi|ha\s+(?:deciso|escluso|affermato|ritenuto|stabilito|"
                      r"riconosciuto|accertato|chiarito))\w*")
_PAGE = re.compile(r"(?i)(?:\bp(?:ag|p)?\.|\bpagin[ae]\b)\s*(\d{1,4})\b")
# The Court as the one who says it, and the others a sentence may rightly say it of.
_COURT = re.compile(r"(?i)\b(?:la\s+(?:suprema\s+)?corte(?!\s+d)|la\s+cassazione|le\s+sezioni\s+unite|"
                    r"i\s+giudici\s+di\s+legittimit[àa]|il\s+collegio)\b")
_OTHERS = re.compile(r"(?i)ricorrent|procurator|\bp\.\s?g\.|difes|motiv[oi]\s+di\s+ricorso|\bmotivo\b|"
                     r"giudic[ei]\s+(?:di\s+merito|d.appello|di\s+primo)|corte\s+d.(?:appello|assise)|primo\s+grado|"
                     r"imputat|parte\s+civile|sostenev|\bdeduce|\blamenta|"
                     r"(?:riport|riferisc|riassum|ricostruisc|richiam)\w*\s+(?:che\b|(?:il|i|la|le|l')\s*"
                     r"(?:motiv|tesi|censur|doglian|argoment|ricors|sentenz|decision))")
# "Nel nostro caso, invece, ...": a sentence on our case, set against the precedent - the distinguishing.
_OUR_CASE = re.compile(r"(?i)\bnel\s+(?:nostro|presente)\b|\bnel\s+caso\s+(?:nostro|specifico|concreto|di\s+specie|"
                       r"in\s+esame|attuale|presente)|\bin\s+questo\s+caso|\btuttavia\b|\ba\s+differenza\b|"
                       r"\binvece\b|\bnostr[oaie]\b|\bdobbiamo\b|\boccorre\s+provare")

SYSTEM = """Sei un avvocato revisore. Controlli ciò che un documento attribuisce a una sentenza, sul testo della \
sentenza. Una citazione non rende vera l'affermazione che la precede.

Per ogni AFFERMAZIONE numerata PRIMA copia in "passo" il passo della sentenza più vicino a ciò che afferma (vuoto \
se non c'è), POI scegli il supporto leggendo quel passo:
- espresso: la sentenza lo dice in un passo delle pagine date. "passo" = 10-30 parole della sentenza copiate \
ESATTAMENTE, senza cambiarne nessuna, e "pagina" = la sua pagina [p. N].
- desumibile: segue da uno o più passi, ma la sentenza non lo dice così. "passo" = il passo principale.
- tesi: è un argomento di chi scrive (sul nostro caso o su come usare la sentenza), non attribuito alla Corte.
- non_trovato: è attribuito alla sentenza ma nelle pagine date non c'è.
- contraddetto: la sentenza dice il contrario, o lo dice in un altro verso. "passo" = la frase che lo contraddice.
- non_attribuisce: la frase non attribuisce alcun contenuto alla sentenza (es. dice lo scopo del documento).
Ogni pagina è intestata con chi parla: nel FATTO la sentenza riferisce le imputazioni, le sentenze di merito e i \
motivi dei ricorrenti. Una frase che attribuisce alla Corte ciò che sta solo lì è contraddetto o non_trovato, mai \
espresso. Una frase che dice che la Corte NON fa, NON considera o NON dimostra qualcosa parla della sentenza: non è \
una tesi; se la sentenza lo fa (anche in un'altra pagina data), è contraddetto con quel passo.
"riscrittura": per desumibile, non_trovato e contraddetto la frase riscritta fedele alla sentenza: «La Corte \
afferma ...» solo per ciò che è espresso, «Dalla motivazione può desumersi ...» per il desumibile, «Si può \
sostenere che ...» per una tesi; altrimenti vuota.

CONTRADDIZIONI: le coppie di blocchi del DOCUMENTO che affermano cose incompatibili sullo STESSO fatto, sulla \
stessa cifra o su ciò che dice la sentenza: per esempio un blocco scrive che la Corte esclude una cosa e un altro \
che la afferma. NON è una contraddizione dire che nel nostro caso i fatti sono diversi da quelli della sentenza \
(è il distinguishing), né una ripetizione. "frase_a" e "frase_b" = le due frasi incompatibili copiate esattamente \
dai due blocchi. Nessuna se non ce ne sono.
Rispondi solo con il JSON richiesto."""

_VERDICTS = ("espresso", "desumibile", "tesi", "non_trovato", "contraddetto", "non_attribuisce")


def _squash(text: Any) -> str:
    return collapse(str(text))


def _blocks(document: dict[str, Any] | None) -> dict[tuple[int, int], str]:
    """The text of every block of the document by (page, block)."""
    return {(p, b): t for p, b, t in located(document)}


def claims(document: dict[str, Any] | None, labels: list[str], written: str | None) -> list[dict[str, Any]]:
    """The sentences of the document that speak of the decision: [{page, block, sentence, cites}]. With
    `written`, only those this run wrote."""
    fresh = plain(written) if written is not None else None
    out: list[dict[str, Any]] = []
    for page, block, text in located(document):
        for sentence in sentences(text):
            sentence = _squash(sentence)
            if len(sentence.split()) < 8:
                continue
            names = any(label.lower() in sentence.lower() for label in labels)
            if not (names or ATTRIBUTED.search(sentence)):
                continue
            if fresh is not None and plain(sentence) not in fresh:
                continue
            out.append({"page": page, "block": block, "sentence": sentence,
                        "cites": [int(n) for n in _PAGE.findall(sentence)]})
    # Past the limit, the sentences that say what the Court says come first, in the document's order.
    ranked = sorted(range(len(out)), key=lambda i: (not _ASSERTS.search(out[i]["sentence"]), i))[:MAX_CLAIMS]
    return [out[i] for i in sorted(ranked)]


def sources(found: list[dict[str, Any]], pages: dict[int, str], limit: int = SOURCE_CHARS,
            court: set[int] | None = None, reasons: list[int] | tuple[int, ...] = ()) -> list[tuple[int, str]]:
    """The decision's pages the check reads, the first to be read first: the ones each sentence cites (and the
    next), else the two that share most of its words. Then `reasons`, the pages of the ratio in the decision's
    matrix, read whatever the sentences cite ("la Corte non dimostra" is checked against what the Court does
    show) - after the cited ones, since the matrix may have missed the decisive page. With the decision's map,
    last the page of the Court's reasons closest to each sentence: a sentence citing a party's ground is read
    against what the Court decided."""
    wanted: list[int] = []
    closest: list[int] = []
    tokens = {p: set(plain(t).split()) for p, t in pages.items()}
    for claim in found:
        words = set(plain(claim["sentence"]).split())
        if claim["cites"]:
            wanted += [p for n in claim["cites"] for p in (n, n + 1) if p in pages]
        else:
            wanted += sorted(pages, key=lambda p: -len(words & tokens[p]))[:2]
        if court:
            closest += sorted((p for p in pages if p in court), key=lambda p: -len(words & tokens[p]))[:1]
    wanted = wanted + [p for p in reasons if p in pages][:2] + closest
    chosen: dict[int, str] = {}
    used = 0
    for page in dict.fromkeys(wanted):
        text = pages[page][:limit // 3]
        if used + len(text) > limit:
            continue
        chosen[page] = text
        used += len(text)
    return list(chosen.items())


def schema(count: int) -> dict[str, Any]:
    return {"type": "object", "properties": {
        "affermazioni": {"type": "array", "minItems": count, "maxItems": count, "items": {
            "type": "object", "properties": {
                "n": {"type": "integer", "enum": list(range(1, count + 1))},
                "passo": {"type": "string", "maxLength": 300},
                "pagina": {"type": "integer", "minimum": 0},
                "supporto": {"type": "string", "enum": list(_VERDICTS)},
                "riscrittura": {"type": "string", "maxLength": 400}},
            "required": ["n", "passo", "pagina", "supporto", "riscrittura"]}},
        "contraddizioni": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "properties": {
                "pagina_a": {"type": "integer", "minimum": 1}, "blocco_a": {"type": "integer", "minimum": 1},
                "pagina_b": {"type": "integer", "minimum": 1}, "blocco_b": {"type": "integer", "minimum": 1},
                "frase_a": {"type": "string", "maxLength": 300}, "frase_b": {"type": "string", "maxLength": 300},
                "perche": {"type": "string", "maxLength": 300}},
            "required": ["pagina_a", "blocco_a", "frase_a", "pagina_b", "blocco_b", "frase_b", "perche"]}}},
        "required": ["affermazioni", "contraddizioni"]}


def messages(label: str, found: list[dict[str, Any]], chosen: list[tuple[int, str]],
             document: dict[str, Any] | None, secs: list[outline.Section] | None = None) -> list[dict[str, str]]:
    listed = "\n".join(f"{i}. [pagina {c['page']}, blocco {c['block']}] {c['sentence']}" for i, c in enumerate(found, 1))

    def head(page: int, body: str) -> str:
        voice = outline.passage_label(secs, page, body) if secs else ""
        return f"[p. {page} · {voice}]" if voice else f"[p. {page}]"

    text = "\n\n".join(f"{head(page, body)}\n{body}" for page, body in chosen)
    whole = numbered(located(document))[:DOCUMENT_CHARS]
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"SENTENZA {label} (pagine pertinenti):\n{text}\n\nAFFERMAZIONI DEL DOCUMENTO "
                                        f"SULLA SENTENZA:\n{listed}\n\nDOCUMENTO (per le contraddizioni):\n{whole}"}]


def misattributed(claim: dict[str, Any], secs: list[outline.Section] | None, pages: dict[int, str]) -> str:
    """Who really says what a sentence gives the Court, on the pages it cites: "La Corte esclude l'assorbimento
    (p. 8)" where p. 8 is the Procuratore generale's third ground. Where the Court speaks, the passage the sentence
    takes up may still be the Court retelling the judge below or a party: «La Corte ipotizza un anno (p. 64)» is
    «La Corte torinese ipotizza il tempo di un anno» there. "" when the sentence names who says it, cites no
    page, or the passage it takes up is the Court's own (or not found)."""
    sentence = claim["sentence"]
    if not secs or not claim["cites"] or not _COURT.search(sentence) or _OTHERS.search(sentence) \
            or outline.names_judge(sentence):
        return ""
    court = outline.court_pages(secs, sorted(pages.items()))
    cited = [p for p in claim["cites"] if p in pages]
    if not cited:
        return ""
    if not any(p in court for p in cited):
        return outline.label(outline.voice_at(secs, cited[0], 0))
    said = _PAGE.sub("", sentence)
    for page in cited:
        found = outline.anchor(said, pages, page, (0, 1))
        if found.share >= outline.ANCHORED and (who := outline.speaker_of(found.sentence, said)) and not who.judged:
            return f"lì la Corte riferisce {who.who}, {who.kind} (p. {found.page})"
    return ""


# The verse of a sentence: "esclude", "manca", "non" against "ha causato". A passage found for a sentence that
# says the opposite is not its confirmation (run A: "la Corte erroneamente ritenuto che l'omissione non fosse
# isolata", the opposite of the Court).
_NEGATION = re.compile(r"(?i)\b(?:non|né|mai|nessun\w*|niente|nulla|manca\w*|esclu(?:de|dono|so|sa|si|se|sione|dere)|"
                       r"senza|neg(?:a|ano|ato|ata|ati|are|azione)|assen(?:za|te|ti)|insussist\w*|inesist\w*)\b")


def _verse(text: str) -> int:
    return len(_NEGATION.findall(_PAGE.sub("", text))) % 2


def judge(found: list[dict[str, Any]], data: dict[str, Any], decision: dict[int, str],
          document: dict[str, Any] | None,
          secs: list[outline.Section] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(claims with their verdict, contradictions). A verdict that rests on a passage keeps it only when the
    passage is in the decision; "contraddetto" without it is not an accusation, "espresso" without it is not a
    confirmation: both become "non_verificato". A passage that confirms a sentence must say it in the same
    verse: one negation apart, it is "verso_dubbio" (to be read again, not an accusation). A contradiction counts
    with both sentences in their blocks."""
    text = "\n".join(decision.values())
    verdicts = {v.get("n"): v for v in data.get("affermazioni") or [] if isinstance(v, dict)}
    for i, claim in enumerate(found, 1):
        v = verdicts.get(i) or {}
        verdict = v.get("supporto") if v.get("supporto") in _VERDICTS else "non_verificato"
        passage = _squash(v.get("passo", ""))
        shown = bool(passage) and quote_found(passage, text)
        if verdict in ("espresso", "desumibile", "contraddetto") and not shown:
            verdict = "non_verificato"
        elif verdict in ("espresso", "desumibile") and _verse(claim["sentence"]) != _verse(passage):
            verdict = "verso_dubbio"
        claim.update(verdict=verdict, passage=passage if shown else "",
                     source_page=page_of(passage, decision, v.get("pagina")) if shown else 0,
                     rewrite=_squash(v.get("riscrittura", "")))
        # Who speaks on the cited page needs no model: the judgment's own headings say it.
        if voice := misattributed(claim, secs, decision):
            claim.update(verdict="voce_errata", voice=voice)
    blocks = _blocks(document)
    clashes = []
    for c in data.get("contraddizioni") or []:
        if not isinstance(c, dict):
            continue
        a, b = (c.get("pagina_a"), c.get("blocco_a")), (c.get("pagina_b"), c.get("blocco_b"))
        why = _squash(c.get("perche", ""))
        pair = (str(c.get("frase_a", "")), str(c.get("frase_b", "")))
        if a != b and a in blocks and b in blocks and why \
                and quote_found(pair[0], blocks[a]) and quote_found(pair[1], blocks[b]) \
                and all(ATTRIBUTED.search(s) and not _OUR_CASE.search(s) for s in pair):
            clashes.append({"a": a, "b": b, "why": why, "sentences": (_squash(c["frase_a"]), _squash(c["frase_b"]))})
    return found, clashes


def page_of(passage: str, pages: dict[int, str], claimed: Any) -> int:
    """The page the passage is on: the one the model gave when it is there, else the page it is found on (the
    first of two when it runs over the break). The lawyer opens the page the warning names: it must be right."""
    if isinstance(claimed, int) and quote_found(passage, pages.get(claimed, "")):
        return claimed
    numbers = sorted(pages)
    for p in numbers:
        if quote_found(passage, pages[p]):
            return p
    for p, q in pairwise(numbers):
        if quote_found(passage, f"{pages[p]}\n{pages[q]}"):
            return p
    return 0


def carried(previous: list[dict[str, Any]], clashes: list[dict[str, Any]], document: dict[str, Any] | None,
            changed: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The verdicts of an earlier check that still stand: their sentence is still in its block and was not
    written again since. Contradictions stand while both sentences are still there."""
    blocks = _blocks(document)
    fresh = plain(changed)
    kept = [c for c in previous if (c["page"], c["block"]) in blocks
            and plain(c["sentence"]) in plain(blocks[(c["page"], c["block"])]) and plain(c["sentence"]) not in fresh]
    standing = [c for c in clashes if c["a"] in blocks and c["b"] in blocks
                and quote_found(c["sentences"][0], blocks[c["a"]]) and quote_found(c["sentences"][1], blocks[c["b"]])]
    return kept, standing


def problems(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What must change: a contradicted sentence; one the pages do not carry, or only by inference, written as
    what the Court says."""
    return [c for c in found if c.get("verdict") in ("contraddetto", "voce_errata", "verso_dubbio")
            or (c.get("verdict") in ("non_trovato", "desumibile") and _ASSERTS.search(c["sentence"]))]


def unqualified(document: dict[str, Any] | None, natures: dict[int, list[tuple[str, int]]],
                written: str | None) -> list[dict[str, Any]]:
    """The decision's figures written without the nature the decision gives them ("risarcimento" for the
    confisca): [{page, block, sentence, amount, natures}]. With `written`, only sentences this run wrote."""
    if not natures:
        return []
    fresh = plain(written) if written is not None else None
    out = []
    for page, block, text in located(document):
        for sentence in sentences(text):
            if fresh is not None and plain(sentence) not in fresh:
                continue
            for amount in amounts_in(sentence):
                given = natures.get(amount)
                if not given:
                    continue
                low = sentence.lower()
                if not any(w in low for nature, _ in given for w in _keywords(nature)):
                    out.append({"page": page, "block": block, "sentence": _squash(sentence),
                                "amount": amount, "natures": given})
    return out


_GENERIC = frozenset({"somma", "importo", "valore", "della", "delle", "degli", "dello"})


def _keywords(nature: str) -> list[str]:
    """"confisca per equivalente ex art. 19" -> ["confisc", "equival"]: the stems of the nature's main words."""
    return stems(nature, skip=_GENERIC)[:2] or [nature.lower()[:7]]


_NUMBER_WORDS = (r"\w*(?:uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|tredici|quattordici|"
                 r"quindici|sedici|diciassette|diciotto|diciannove|venti|ventuno|trenta|quaranta|cinquanta)")
# The data a ratio stands on: dates, durations, years, the names of places and plants.
_DATUM = re.compile(rf"(?i:\b(?:\d{{1,2}}\s+)?(?:{MONTH_NAMES})\s+(?:del\s+)?\d{{4}}\b|"
                    rf"\b(?:\d+|{_NUMBER_WORDS})\s+(?:mesi|anni|giorni|settimane)\b|\b(?:19|20)\d{{2}}\b)|"
                    r"(?<=[a-zà-ù,;:] )[A-Z][a-zà-ù]{3,}\b")
_NOT_DATA = {"corte", "cassazione", "sezioni", "unite", "procuratore", "tribunale", "stato", "repubblica", "codice",
             "costituzione", "ministero", "regione", "comune", "società", "s.p.a"}


def _data(text: str) -> list[str]:
    return list(dict.fromkeys(d for d in (_squash(m) for m in _DATUM.findall(text))
                              if d.lower() not in _NOT_DATA))


def _lowered(text: str) -> str:
    return collapse(text.lower().replace("'", " "))


# A datum is written into the reasoning when the sentence that carries it also says something of the reason (two
# of its words besides the data): «I dati che mancano sono il 2007, il 2009 e la città di Terni» carries the data
# of p. 64 and none of its reasoning - in run C the server's own request, copied into the memo.
_REASONED = 2


def ratio_gaps(matrix: dict[str, list[dict[str, Any]]], text: str) -> list[dict[str, Any]]:
    """The reasons of the decision whose concrete data the document leaves out: [{page, why, passage, missing,
    events}]. A counterfactual on another plant's real times is answered on those times; "the Court excludes the
    causal link" without them is the ratio in the abstract. Needs no model: the matrix has the data, checked on
    the page. A reason's data are its passage's and those of the dated events that speak of the same thing - not
    every date read on its page (p. 57 is not about the ASL inspection of September 2007)."""
    said = [(_lowered(s), set(stems(s))) for s in sentences(_squash(text))]
    out = []
    for item in matrix.get("ratio", []):
        page = item["pagina"]
        data = _data(f"{item['perche']}. {item['passo']}")
        own = {w for d in data for w in stems(d, shortest=4)}
        reason = set(stems(f"{item['perche']} {item['passo']}")) - own
        events = [c for c in matrix.get("cronologia", []) if len(reason & (
            set(stems(c["evento"])) - {w for d in _data(f"{c['data']}. {c['evento']}") for w in stems(d, shortest=4)}))
            >= _REASONED]
        data += [d for c in events for d in _data(f"{c['data']}. {c['evento']}") if d not in data]
        words = reason | {w for c in events for w in stems(c["evento"])}
        data_words = {w for d in data for w in stems(d, shortest=4)}
        missing = [d for d in data if not any(
            _lowered(d) in low and len((ws - data_words) & words) >= _REASONED for low, ws in said)]
        if len(data) >= 2 and len(missing) * 2 > len(data):
            out.append({"page": page, "why": item["perche"], "passage": item["passo"], "missing": missing,
                        "events": [f"{c['data']}: {c['evento'].rstrip('.')} (p. {c['pagina']})" for c in events]})
    return sorted(out, key=lambda g: -len(g["missing"]))[:2]


_STANDARD_WORDS = re.compile(r"\w{7,}")
_GENERIC_STANDARD = {"giudizio", "criterio", "secondo", "rispetto", "applicato", "applicazione", "standard", "principio",
          "valutazione", "sentenza", "processo", "giudice"}


def standard_gap(matrix: dict[str, list[dict[str, Any]]], text: str) -> dict[str, Any] | None:
    """The standard the decision applies, when the document never states it in the decision's words: "elevata
    credibilità razionale" turned into "probabilità" changes the test the facts must pass. Needs no model."""
    low = fold(text)
    for item in matrix.get("standard", []):
        words = [w for w in dict.fromkeys(_STANDARD_WORDS.findall(fold(item["standard"]))) if w not in _GENERIC_STANDARD]
        missing = [w for w in words if w not in low]
        if len(words) >= 2 and len(missing) * 2 > len(words):
            return {"page": item["pagina"], "standard": item["standard"], "missing": missing}
    return None


def gaps_note(gaps: list[dict[str, Any]], label: str, standard: dict[str, Any] | None = None) -> str | None:
    """The note on what the document's account of the decision leaves out. It quotes the decision and says who
    speaks in each passage; it never restates the matrix's paraphrase as the Court's reasoning (in run C «La Corte
    ipotizza un anno», the Corte torinese's estimate with its subject dropped, went from this note into the memo)
    and has no line the writer could copy as it is."""
    lines = []
    if gaps:
        lines.append(f"LA RATIO DI {label} È NEL DOCUMENTO SENZA I FATTI CONCRETI SU CUI SI FONDA. Rileggi questi "
                     f"passi della sentenza; per ciascuno è indicato chi parla:")
        for g in gaps:
            who = outline.speaker(g["passage"])
            voice = (f"la Corte riferisce {who.who} ({who.kind}): è il suo ragionamento, non quello della Corte"
                     if who else "parla la Corte")
            line = f"- p. {g['page']}, {voice}: «{g['passage']}»."
            if g.get("events"):
                line += " Fatti della sentenza collegati: " + "; ".join(g["events"]) + "."
            lines.append(line)
        # Quoted, not retold: retold, «lo stesso impianto [di Vicenza]» became «l'impianto» and the times moved to
        # the other plant (long_precedent, live I2 step); a quote keeps who and where, and the checker reads it.
        lines.append("Dove spieghi la ratio, riporta tra «» il passo che contiene i fatti concreti, copiato parola "
                     "per parola con la pagina, dicendo chi parla; poi spiega che cosa ne ricava chi parla (chi, "
                     "dove, con quali tempi, rispetto a quale data) e costruisci la prova contraria su quegli stessi "
                     "fatti. Non inserire elenchi di dati né frasi su questo controllo: queste indicazioni non vanno "
                     "nel documento.")
    if standard:
        lines.append(f"LO STANDARD DI {label} NON È NEL DOCUMENTO. A p. "
                     f"{standard['page']} la Corte applica: «{standard['standard']}». Riportalo con le parole della "
                     "sentenza e la pagina dove spieghi il nesso causale, senza semplificarlo, e di' quale prova del "
                     "nostro caso deve raggiungere quello standard.")
    if not lines:
        return None
    lines.append("Usa update_block sui blocchi interessati, poi riepiloga in 1-2 frasi.")
    return system_note(*lines)


def retry_note(bad: list[dict[str, Any]], clashes: list[dict[str, Any]], loose: list[dict[str, Any]],
               label: str, current: dict[tuple[int, int], str]) -> str | None:
    if not (bad or clashes or loose):
        return None
    lines = [f"CONTROLLO DELLE AFFERMAZIONI SU {label}, fatto sul testo della sentenza - una citazione non "
             f"rende vera l'affermazione. Correggi nel documento con gli strumenti:"]
    for c in bad:
        where = f"pagina {c['page']}, blocco {c['block']}"
        if c["verdict"] == "voce_errata":
            cited = ", ".join(str(p) for p in c["cites"])
            line = (f"- {where}: «{c['sentence']}» attribuisce alla Corte ciò che a p. {cited} non dice la Corte "
                    f"({c['voice']}). Riscrivila attribuendola a chi lo sostiene o lo ha ritenuto (per esempio «Il "
                    f"Procuratore generale, con il terzo motivo, sosteneva che ...», «La Corte d'appello aveva "
                    f"ritenuto che ...»), oppure cita il passo in cui la Corte decide quel punto, con la sua pagina.")
        elif c["verdict"] == "verso_dubbio":
            line = (f"- {where}: «{c['sentence']}»: il passo più vicino della sentenza (p. {c['source_page']}) è "
                    f"«{c['passage']}», che sembra dire il contrario. Rileggilo: se la sentenza dice il contrario, "
                    f"riscrivi la frase nel verso della sentenza; se dice la stessa cosa, lasciala.")
        elif c["verdict"] == "contraddetto":
            line = (f"- {where}: «{c['sentence']}» è CONTRADDETTA dalla sentenza, che a p. {c['source_page']} dice: "
                    f"«{c['passage']}». Riscrivila nel verso della sentenza.")
        elif c["verdict"] == "desumibile":
            line = (f"- {where}: «{c['sentence']}» non è detta così dalla sentenza, al più si desume (p. "
                    f"{c['source_page']}: «{c['passage']}»): scrivi «Dalla motivazione può desumersi ...», non «la "
                    f"Corte afferma».")
        else:
            line = (f"- {where}: «{c['sentence']}» è attribuita alla sentenza, ma nelle pagine citate non c'è: "
                    f"indica il passo esatto con la pagina, oppure scrivila come tesi nostra («Si può sostenere "
                    f"che ...»), oppure toglila.")
        if c.get("rewrite"):
            line += f" Una formulazione fedele: «{c['rewrite']}»."
        lines.append(line)
    for c in clashes:
        (pa, ba), (pb, bb) = c["a"], c["b"]
        lines.append(f"- CONTRADDIZIONE tra pagina {pa}, blocco {ba} e pagina {pb}, blocco {bb}: {c['why']}. Una "
                     f"proposizione, una posizione: decidi qual è quella sostenuta dalle fonti e riscrivi l'altro "
                     f"blocco in modo coerente.")
    for c in loose:
        given = "; ".join(f"«{n}» (p. {p})" for n, p in c["natures"])
        lines.append(f"- pagina {c['page']}, blocco {c['block']}: {show_amount(c['amount'])} nella sentenza è "
                     f"{given}; nel documento è scritto senza questa natura («{c['sentence'][:LOOSE_CHARS]}»). Qualificalo "
                     f"come la sentenza (natura, soggetto, provvedimento, e che è di quel processo) o toglilo.")
    touched = sorted({(c["page"], c["block"]) for c in bad + loose} | {x for c in clashes for x in (c["a"], c["b"])})
    lines.append("Testo attuale dei blocchi indicati: " + " | ".join(
        f"pagina {p}, blocco {b}: «{current.get((p, b), '')[:CURRENT_CHARS]}»" for p, b in touched))
    lines.append("Usa update_block con il testo nuovo completo di ciascun blocco. Poi riepiloga in 1-3 frasi solo "
                 "ciò che hai cambiato.")
    return system_note(*lines)


# What the check found, said for what it is: a passage found in the judgment, not a meaning proved.
_SHOWN = {"espresso": "con un passo corrispondente nella sentenza", "desumibile": "desumibil{e} da un passo",
          "tesi": "tesi di chi scrive", "non_trovato": "non trovat{a} nelle pagine citate",
          "contraddetto": "contraddett{a} dalla sentenza", "non_verificato": "non verificabil{e} automaticamente",
          "voce_errata": "attribuit{a} alla Corte, ma nel passo citato parla un altro (giudice di merito o parte)",
          "verso_dubbio": "con un passo vicino che sembra dire il contrario: da rileggere"}


def _shown(verdict: str, count: int = 1) -> str:
    return _SHOWN[verdict].format(a="a" if count == 1 else "e", e="e" if count == 1 else "i")


def report(found: list[dict[str, Any]], clashes: list[dict[str, Any]], loose: list[dict[str, Any]],
           label: str) -> str:
    """The server's account, after the reply: what the decision's pages carry, not what was written."""
    checked = [c for c in found if c.get("verdict") not in (None, "non_attribuisce")]
    if not checked and not clashes and not loose:
        return ""
    counts: dict[str, int] = {}
    for c in checked:
        counts[c["verdict"]] = counts.get(c["verdict"], 0) + 1
    lines = [f"\n\n**Affermazioni attribuite a {label}** (confronto automatico con i passi della sentenza: un passo "
             f"trovato non prova da solo il senso né chi parla): "
             + ", ".join(f"{n} {_shown(v, n)}" for v, n in counts.items()) + "."]
    for c in problems(found):
        line = f"- Da rivedere (pagina {c['page']}, blocco {c['block']}): «{c['sentence'][:SHOWN_CHARS]}» — {_shown(c['verdict'])}"
        if c.get("voice"):
            line += f" ({c['voice']})"
        elif c.get("passage"):
            line += f"; la sentenza, p. {c['source_page']}: «{c['passage'][:SHOWN_CHARS]}»"
        lines.append(line)
    for c in clashes:
        (pa, ba), (pb, bb) = c["a"], c["b"]
        lines.append(f"- Contraddizione tra pagina {pa}, blocco {ba} e pagina {pb}, blocco {bb}: {c['why']}")
    for c in loose:
        given = "; ".join(f"{n} (p. {p})" for n, p in c["natures"])
        lines.append(f"- {show_amount(c['amount'])} senza la sua natura (nella sentenza: {given}), pagina {c['page']}, "
                     f"blocco {c['block']}")
    return "\n".join(lines)
