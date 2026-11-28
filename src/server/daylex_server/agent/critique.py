"""What a turn really changed, and whether the user's critique was really addressed.

A user's critique of a draft ("the €800,000 is a confisca, not damages; the conclusions still ask to annul the
judgment") was answered three times with "corrected" while the document kept the error: the model rewrote one
block, declared the others "already correct" and described changes it never made. The reply is the model's
account; the document is the fact. So:

- the critique is split into checkable points before any edit, each with the sentences of the current document
  that carry the error, located by page and block, and given to the model as a list to work through;
- when the model stops, the document as the run left it (the request's document with every applied call
  replayed) is checked point by point: an erroneous sentence still there is an open point, whatever the reply
  says; a point whose sentence is gone is verified by a second, schema-constrained reading, because a placeholder
  in place of a wrongly qualified amount is not a correction. Open points go back to the model once; the user
  then gets the server's own table, not the model's claim;
- on any turn, a reply that claims edits the calls do not show ("I updated block 2 of page 3", "the rest is
  already correct" without quoting it) gets one more step to do the work or say what it did.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

from ..casefile.document_review import printed_inline
from ..kit.rules import refusal, system_note
from ..kit.textmatch import collapse, fold, quote_found, sentences
from ..tools import BY_NAME, EDITS_OPEN, REGION_SIDES, REMOVES_BLOCK, WRITES_TEXT
from . import articles
from .checks import Call, apply, document_blocks, edits, naming, quoted_to_write, text_of, verbatim_texts, walk_text
from .intents import EDIT_VERBS

MAX_POINTS = 8
CHECKLIST_MAX_TOKENS = 2000
VERIFY_MAX_TOKENS = 1600
_BLOCK_CHARS = 1200
_DOCUMENT_CHARS = 16_000


def located(doc: dict[str, Any] | None) -> list[tuple[int, int, str]]:
    """(page, block, text) for every block with text, numbered as the tools number them."""
    return [(p, b, text) for p, b, block in document_blocks(doc) if (text := collapse(text_of(block)))]


# What a block is, named for a reader of its text alone, who could not tell a note in brackets put in a riquadro, or
# a list of fields that is a table (phase A 28-11, p1-gemma-spark: Spark-X2.5-4B called the two-column tables of
# five extract runs "un elenco di dati in formato testuale").
KIND_NAMES = {"heading": "titolo", "bullets": "elenco", "table": "tabella", "metrics": "indicatori",
              "quote": "citazione", "callout": "riquadro", "image": "immagine"}


def _shown(block: dict[str, Any]) -> str:
    if block.get("type") != "table":
        return text_of(block)
    rows = [block.get("columns") or [], *(block.get("rows") or [])]
    return " / ".join(filter(None, [str(block.get("caption") or ""),
                                    *(" | ".join(map(str, row)) for row in rows if any(row))]))


def located_kinds(doc: dict[str, Any] | None) -> list[tuple[int, int, str, str]]:
    """`located` with each block's kind when it is not a paragraph, and a table row by row."""
    return [(p, b, text, KIND_NAMES.get(block.get("type"), "")) for p, b, block in document_blocks(doc)
            if (text := collapse(_shown(block)))]


# Where a block is, as `numbered` writes it before the block's text: a quote of it alone names no text.
LOCATOR = re.compile(rf"\[pagina \d+, blocco \d+(?:, (?:{'|'.join(KIND_NAMES.values())}))?\]")


def numbered(blocks: Sequence[tuple[int, int, str] | tuple[int, int, str, str]]) -> str:
    """The blocks, each after its place - and its kind, when `located_kinds` gave it."""
    out: list[str] = []
    used = 0
    for p, b, text, *kind in blocks:
        line = f"[pagina {p}, blocco {b}{''.join(f', {k}' for k in kind if k)}] {text[:_BLOCK_CHARS]}"
        if used + len(line) > _DOCUMENT_CHARS:
            out.append("[… il resto del documento è omesso]")
            break
        out.append(line)
        used += len(line)
    return "\n".join(out)


def _where(quote: str, blocks: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    return [(p, b) for p, b, text in blocks if quote_found(quote, text)]


_FAULTS = re.compile(
    r"(?i)\berror[ei]\b|\berrat[oaie]\b|\bsbagliat\w*|\binvertit\w*|\binventat\w*|\bfals[oaie]\b|contraddi\w*|"
    r"incompatibil\w*|non\s+corrispond\w*|\bripet\w*\s+(?:\w+\s+)?(?:\d+|due|tre|quattro|più)\s+volte|"
    r"\bripetizion\w*|hai\s+dichiarato|dichiar\w*\s+di\s+aver|non\s+hai\s+(?:corrett|modificat|recepit|integrat|"
    r"incorporat|toccat|cambiat)\w*|ancora\s+(?:presente|present[ei]|contiene|scritt\w*|l['’]errore)|"
    r"resta(?:no)?\s+(?:ancora|invariat\w*)|va(?:nno)?\s+(?:corrett|rivist|riscritt|tolt|eliminat)\w*|"
    r"da\s+correggere|\bcritic\w*|\bcontestazion\w*|non\s+recepit\w*|\bimprecis\w*|\bfuorviant\w*|"
    r"non\s+(?:è|e'|sono)\s+(?:corrett|vero|ver[ie]\b)")
_REFERS = re.compile(r"(?i)\b(?:errori|punti|critiche|osservazioni|correzioni)\s+(?:sopra\s+)?(?:elencat|indicat|"
                     r"segnalat|precedent|di\s+prima)\w*|correggi\w*\s+(?:tutti\s+)?(?:gli|questi|quegli)\s+errori|"
                     r"come\s+(?:ti\s+)?(?:ho\s+)?(?:detto|scritto|segnalato|indicato)")


def is_critique(text: str) -> bool:
    found = len(_FAULTS.findall(text))
    return found >= 2 or (found == 1 and len(text) > 400)


def critique_of(prompt: str, earlier: list[str]) -> str:
    """The critique this turn must address: the request itself, or the earlier message it points to."""
    if is_critique(prompt):
        return prompt
    if _REFERS.search(prompt):
        previous = next((t for t in reversed(earlier) if is_critique(t)), "")
        if previous:
            return f"{previous}\n\n{prompt}"
    return ""


CHECKLIST_SYSTEM = """Sei un revisore di documenti. L'utente ha segnalato problemi nella bozza. \
Scomponi la critica in punti distinti e verificabili sul documento (al massimo 8), nell'ordine della critica.

Per ogni punto:
- problema: l'errore, in una frase, con le parole dell'utente.
- correzione: che cosa deve dire il documento dopo la correzione, in una frase. Solo ciò che la critica dice o \
implica: non inventare fatti, date o importi.
- testo_errato: le frasi del DOCUMENTO ATTUALE che contengono quell'errore, copiate parola per parola (da 4 a 30 \
parole ciascuna). Se lo stesso errore compare in più blocchi, riportale tutte. Lista vuota solo se il problema \
è qualcosa che manca del tutto.

Un errore ripetuto in punti diversi del documento è UN punto con più frasi. Non aggiungere punti che la critica \
non contiene. Rispondi solo con il JSON richiesto."""


def checklist_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"punti": {"type": "array", "minItems": 1, "maxItems": MAX_POINTS, "items": {
            "type": "object",
            "properties": {
                "problema": {"type": "string", "minLength": 10, "maxLength": 300},
                "correzione": {"type": "string", "minLength": 10, "maxLength": 400},
                "testo_errato": {"type": "array", "maxItems": 6,
                                 "items": {"type": "string", "minLength": 8, "maxLength": 300}},
            },
            "required": ["problema", "correzione", "testo_errato"],
        }}},
        "required": ["punti"],
    }


def checklist_messages(critique: str, document: dict[str, Any] | None) -> list[dict[str, str]]:
    return [{"role": "system", "content": CHECKLIST_SYSTEM},
            {"role": "user", "content": f"DOCUMENTO ATTUALE:\n{numbered(located(document))}\n\n"
                                        f"CRITICA DELL'AVVOCATO:\n{critique[:8000]}"}]


def checklist(data: dict[str, Any], document: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The points, each erroneous sentence kept only if it is really in the document, with where it is."""
    blocks = located(document)
    points = []
    for raw in (data.get("punti") or [])[:MAX_POINTS]:
        problem = collapse(str(raw.get("problema", "")))
        if not problem:
            continue
        quotes = []
        for quote in raw.get("testo_errato") or []:
            quote = collapse(str(quote))
            if quote and (where := _where(quote, blocks)) and quote not in (q for q, _ in quotes):
                quotes.append((quote, where))
        points.append({"problem": problem, "fix": collapse(str(raw.get("correzione", ""))),
                       "quotes": quotes, "status": "open", "evidence": ""})
    return points


def _places(where: list[tuple[int, int]]) -> str:
    return "; ".join(f"pagina {p}, blocco {b}" for p, b in where)


def checklist_note(points: list[dict[str, Any]]) -> str:
    lines = ["PUNTI DELLA CRITICA DA CORREGGERE NEL DOCUMENTO (il sistema li ricontrolla tutti sul documento alla "
             "fine; correggili TUTTI con gli strumenti, in ogni blocco dove compaiono, senza segnaposti al posto dei "
             "dati da riqualificare. Per ogni blocco indicato usa update_block con il testo nuovo completo scritto "
             "da capo, o remove_block se quel testo non deve esserci):"]
    for i, point in enumerate(points, 1):
        line = f"{i}. {point['problem']} → {point['fix']}"
        if point["quotes"]:
            line += " Testo attuale da riscrivere: " + "; ".join(f"«{q}» ({_places(w)})" for q, w in point["quotes"])
        lines.append(line)
    return "\n".join(lines)


VERIFY_SYSTEM = """Sei un avvocato revisore. Per ogni punto della critica decidi se il DOCUMENTO FINALE lo ha \
davvero corretto.

- corretto: il documento ora dice ciò che chiede la correzione, e l'errore non compare in nessun blocco.
- parziale: corretto in un punto ma non in un altro, oppure l'errore è sparito ma il documento non dice ancora \
ciò che serve (un segnaposto come [importo] al posto di un dato da riqualificare NON è una correzione).
- non corretto: l'errore resta, anche detto con altre parole.

Per ogni punto PRIMA copia in "prova" la frase del DOCUMENTO FINALE, parola per parola, che riguarda quel punto \
(vuota solo se ciò che serve manca del tutto), POI decidi l'esito leggendo quella frase: se dice ciò che chiede \
la correzione e l'errore non compare altrove, è corretto. Giudica solo sul testo del documento, non su ciò che è stato \
dichiarato nella risposta. Rispondi solo con il JSON richiesto."""

_VERDICTS = {"corretto": "fixed", "parziale": "partial", "non corretto": "open"}


def verify_schema(count: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"verifiche": {"type": "array", "minItems": count, "maxItems": count, "items": {
            "type": "object",
            "properties": {
                "punto": {"type": "integer", "enum": list(range(1, count + 1))},
                "prova": {"type": "string", "maxLength": 300},
                "esito": {"type": "string", "enum": list(_VERDICTS)},
            },
            "required": ["punto", "prova", "esito"],
        }}},
        "required": ["verifiche"],
    }


def verify_messages(points: list[dict[str, Any]], final: dict[str, Any] | None) -> list[dict[str, str]]:
    listed = "\n".join(f"{i}. Problema: {p['problem']} Correzione richiesta: {p['fix']}" for i, p in enumerate(points, 1))
    return [{"role": "system", "content": VERIFY_SYSTEM},
            {"role": "user", "content": f"DOCUMENTO FINALE:\n{numbered(located(final))}\n\nPUNTI DELLA CRITICA:\n{listed}"}]


def still_there(points: list[dict[str, Any]], final: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Each point's erroneous sentences still in the final document: the deterministic half of the check."""
    blocks = located(final)
    for point in points:
        point["left"] = [(q, where) for q, _ in point["quotes"] if (where := _where(q, blocks))]
    return points


def judge(points: list[dict[str, Any]], data: dict[str, Any], final: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The status of every point: an erroneous sentence still in the document keeps it open whatever the reading
    says; "corretto" counts only with a sentence of the final document that shows it."""
    blocks = located(final)
    verdicts = {v.get("punto"): v for v in data.get("verifiche") or [] if isinstance(v, dict)}
    for i, point in enumerate(points, 1):
        verdict = verdicts.get(i) or {}
        status = _VERDICTS.get(str(verdict.get("esito", "")), "unknown")
        evidence = collapse(str(verdict.get("prova", "")))
        shown = bool(evidence) and any(quote_found(evidence, text) for _, _, text in blocks)
        if point.get("left"):
            status = "open"
        elif not shown and (status == "fixed" or status in ("open", "partial") and (evidence or point["quotes"])):
            status = "unknown"
        point["status"] = status
        point["evidence"] = evidence if shown else ""
    return points


def beyond_request(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                   args: dict[str, Any]) -> list[tuple[int, int]]:
    """The blocks of the request's document that this call changes and the request does not name, in a run that
    changes a block the request does name (rfc/046 D2), numbered as before the call. A block is named by a word or
    a number of the request no other block holds, or by being in an article the request places its edit in (q8_hard
    urbanistica-articolo: the sentence of art. 12 also quoted by art. 18, whose «dichiarazione della controparte»
    named it alone, art. 12's paragraph was refused as one the request does not name); it is changed when its text
    is no longer in the document - blocks are compared, never phrases. Empty when the request names no block, or the
    run changes none it names."""
    if name not in EDITS_OPEN:
        return []
    start = apply(document, [])
    original = located(start)
    held = [naming(text) for _, _, text in original]
    seen = Counter(token for tokens in held for token in tokens)
    asked = {token for token in naming(request) if seen[token] == 1}
    _, inside = articles.confined(request, start)
    named = Counter(text for (p, b, text), tokens in zip(original, held, strict=True)
                    if tokens & asked or (p, b) in inside)
    after = Counter(text for _, _, text in located(apply(document, [*calls, Call(name, args, {"ok": True})])))
    if not named - after:
        return []
    others = Counter(text for _, _, text in original) - named
    before = located(apply(document, calls))
    lost = (others - after) - (others - Counter(text for _, _, text in before))
    where = []
    for p, b, text in before:
        if lost[text] > 0:
            lost[text] -= 1
            where.append((p, b))
    return where


# A request that says this wants sentences out: what an edit leaves out is then its point, not a loss.
_SHORTENS = re.compile(r"(?i)\b(?:togli|elimin|rimuov|cancell|espung|accorci|riduc|sintetizz|riassum|riscriv|"
                       r"riformul|semplific|condens|snellisc|abbrevi|concis|tagli)\w*")


def dropped_sentences(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                      args: dict[str, Any]) -> list[str]:
    """The sentences of the request's document this call leaves out that the request neither names nor asks to take
    out: the note rewritten whole by update_block without the fact the request said to keep (beyond_request, inside
    a block). Left out: nowhere in the document afterwards, and under half its words in what the call wrote. Named:
    two of its words are the request's."""
    if name not in EDITS_OPEN or name in REMOVES_BLOCK or _SHORTENS.search(request):
        return []
    before = Counter(text for _, _, text in located(apply(document, calls)))
    after = Counter(text for _, _, text in located(apply(document, [*calls, Call(name, args, {"ok": True})])))
    if not (gone := before - after):
        return []
    original = fold(" ".join(text for _, _, text in located(apply(document, []))))
    now = fold(" ".join(after.elements()))
    wrote, asked = naming(" ".join((after - before).elements())), naming(request)
    out = []
    for sentence in (s for text in gone for s in sentences(text)):
        tokens = naming(sentence)
        if (len(tokens) >= 3 and fold(sentence) in original and fold(sentence) not in now
                and len(tokens & asked) < 2 and 2 * len(tokens & wrote) < len(tokens)):
            out.append(sentence)
    return out


def drifted(request: str, document: dict[str, Any] | None, name: str, args: dict[str, Any]) -> list[tuple[str, str]]:
    """(asked, written) for each new sentence this call writes that nearly copies one the request asks for word for
    word ("esattamente", "alla lettera"...) without being it: "Il verbale di pignoramento attesta..." for "Il verbale
    attesta...". The sentences asked are verbatim_texts', the ones as_given writes as asked when the call slips a letter;
    nearly, when it holds three in five of their words, however many of its own it adds ("Il perito ha escluso la
    sussistenza di un danno..." for "Il perito esclude un danno..."). A sentence the request or the document already
    holds is a copy; one the document holds word for word is written, and a sentence on it is no drift."""
    if name not in WRITES_TEXT or not (asked := verbatim_texts(request)):
        return []
    written = str(args.get("replace") or "") if name == "replace_text" else text_of(args)
    held, now, kept = fold(f"{request}\n{text_of(document)}"), fold(written), fold(text_of(document))
    out = []
    for sentence in sentences(written):
        tokens = naming(sentence)
        if len(tokens) < 4 or fold(sentence) in held:
            continue
        near = max(asked, key=lambda a: len(tokens & naming(a)) / len(tokens | naming(a)), default=None)
        if (near is not None and fold(near) not in now and fold(near) not in kept
                and 5 * len(tokens & naming(near)) >= 3 * len(naming(near))):
            out.append((near, sentence))
    return out


def duplicate_block(document: dict[str, Any] | None, calls: list[Call], name: str,
                    args: dict[str, Any]) -> str | None:
    """The refusal for a block written identical to another block of the document, else None: the critique turn
    that "corrected" a paragraph by copying the one before it."""
    if name not in ("update_block", "insert_block"):
        return None
    content = args.get("content")
    if isinstance(content, dict) and content.get("type") not in (None, "paragraph", "quote", "callout"):
        return None
    text = fold(text_of(content))
    words = text.split()
    if len(words) < 20:
        return None
    mine = _shingles(words)
    target = (args.get("page"), args.get("block")) if name == "update_block" else None
    for p, b, other in located(apply(document, calls)):
        if (p, b) == target:
            continue
        theirs = _shingles(fold(other).split())
        if theirs and len(mine & theirs) / len(mine | theirs) >= 0.6:
            same = "identico" if fold(other) == text else "quasi identico"
            out = refusal(f"questo testo è {same} a quello del blocco {b} di pagina {p}: due blocchi che "
                   f"dicono la stessa cosa sono una ripetizione. Ogni paragrafo deve aggiungere un fatto, una prova, "
                   f"un'inferenza o una conseguenza nuova.")
            if target:
                out += (f" Se il blocco {target[1]} di pagina {target[0]} ripeteva il blocco {b}, toglilo con "
                        f"remove_block (pagina {target[0]}, blocco {target[1]}); altrimenti riscrivilo con il "
                        f"passaggio successivo dell'argomento.")
            else:
                out += " Scrivi il passaggio successivo dell'argomento, o non aggiungere il blocco."
            return out
    return None


# A request that asks for a copy: «duplica la seconda pagina», «copia il paragrafo …».
_COPIES = re.compile(r"(?i)\b(?:duplic|copi|ripet)\w*")


def copied_page(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                args: dict[str, Any]) -> str | None:
    """The refusal for a page added with blocks the document already holds word for word, at least half of them, when
    the request asks for no copy (q8_hard ambiente-composta on src27: asked to add a paragraph at the end of page 2,
    the 9B added a third page repeating page 2, the paragraph the request deletes with it); else None."""
    if name != "add_page" or _COPIES.search(request) or not isinstance(page := args.get("page"), dict):
        return None
    texts = [text for block in page.get("blocks") or [] if isinstance(block, dict) and (text := collapse(text_of(block)))]
    held = {text for _, _, text in located(apply(document, calls))}
    if not (repeated := [text for text in texts if text in held]) or 2 * len(repeated) < len(texts):
        return None
    return refusal(f"questa pagina ripete blocchi che il documento ha già, come «{repeated[0]}»: non aggiungere una "
                   "pagina che li copia. Per aggiungere un paragrafo in fondo a una pagina usa insert_block con quella "
                   "pagina e senza position; per cambiare un blocco usa update_block o replace_text, per toglierlo "
                   "remove_block.")


def _shingles(words: list[str]) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


_BEFORE_SIGNATURE = re.compile(r"(?i)\b(?:prima|sopra)\s+(?:del(?:la)?|alla|la)\s+(?:firma|sottoscrizione)\b")
_SIGNATURE = re.compile(r"\bAvv(?:\.|ocat[oa])\s+[A-ZÀ-Ý]")


def _after_signature(document: dict[str, Any] | None) -> tuple[int, int, str] | None:
    """The page and block of the document's last signature ("Avv. Giulia Bianchi"), with every text that follows
    it: the rest of that block and the blocks after it."""
    blocks = located(document)
    for i in range(len(blocks) - 1, -1, -1):
        p, b, text = blocks[i]
        if signed := list(_SIGNATURE.finditer(text)):
            return p, b, "\n".join([text[signed[-1].end():], *(t for _, _, t in blocks[i + 1:])])
    return None


def written_after_signature(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                            args: dict[str, Any]) -> str | None:
    """The refusal for a write that puts text after the signature when the request asks for it before ("aggiungi
    prima della firma le coordinate per il pagamento"), with the place to insert it; else None."""
    if name not in EDITS_OPEN or not _BEFORE_SIGNATURE.search(request):
        return None
    current = apply(document, calls)
    before, after = _after_signature(current), _after_signature(apply(current, [Call(name, args, {"ok": True})]))
    if before is None or after is None or after[2] == before[2]:
        return None
    page, block, _ = before
    return refusal(f"la richiesta chiede questo testo prima della firma, e questa chiamata lo scrive dopo la firma "
                   f"(pagina {page}, blocco {block}). Lascia la firma com'è e inserisci il nuovo testo in un blocco "
                   f"nuovo prima di quel blocco: insert_block con page {page} e position {block}.")


# A passage of the document the request puts new text right after: "Dopo la frase «X» aggiungi…", "Annota «Y» subito
# dopo «X»".
_AFTER_PASSAGE = re.compile(r"(?i)\b(?:subito\s+)?dopo\s+(?:la\s+frase\s+|il\s+passo\s+|le\s+parole\s+)?«([^«»\n]{3,300})»")


def placed_apart(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                 args: dict[str, Any]) -> str | None:
    """The refusal for a block inserted with text the request puts right after a passage the document holds: that
    text goes in the passage's own block, after it (q8_hard appunto_nuovo: the 9B wrote «(appunto: …)» in a paragraph
    of its own 14 times in 16, the note moved away from the sentence it annotates). The call to send instead is
    written out: told only how, the 9B rewrote the whole block and lost its reference (consumatori on src27)."""
    if name != "insert_block":
        return None
    current = text_of(apply(document, calls))
    held = [p for p in (m[1] for m in _AFTER_PASSAGE.finditer(request)) if quote_found(p, current)]
    if not held:
        return None
    added = collapse(text_of(args.get("block")))
    replace = f"replace «{held[0]} {added}»" if added else "in replace la stessa frase seguita dal nuovo testo"
    return refusal(f"la richiesta mette il nuovo testo subito dopo «{held[0]}», nello stesso blocco di quella frase: "
                   f"non inserire un blocco nuovo. Usa replace_text con find «{held[0]}» e {replace}, nella forma che "
                   "la richiesta indica; il resto del blocco resta com'è.")


# A note the request adds, and the brackets it asks for: «aggiungi l'appunto «…», tra parentesi come gli altri appunti
# del documento», «annota «…» subito dopo «…», nello stesso modo degli altri appunti della nota».
_NEW_NOTE = re.compile(r"(?i)\b(?:appunto|annot\w*|nota)\s+«([^«»\n]{2,300})»")
_LIKE_OTHERS = re.compile(r"(?i)\b(?:come|nello\s+stesso\s+modo\s+de\w*)\s+(?:gli\s+|le\s+)?altr[ie]\s+"
                          r"(?:appunti|annotazioni|note)\b")
_IN_BRACKETS = re.compile(r"(?i)\b(?:tra|fra|in)\s+parentesi\b")
_BRACKETED = re.compile(r"\([^()\n]+\)")
# The label the document's notes open with: «(appunto: sentire il consulente tecnico)».
_NOTE_LABEL = re.compile(r"\(([^\W\d]+):\s")


def note_unbracketed(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                     args: dict[str, Any]) -> str | None:
    """The refusal for a write of the note a request adds in brackets, as the document's other notes are, left out
    of them, written twice, in marks no one asked for or with another note of the document beside it (q8_hard
    appunto_nuovo on src27, 3 runs in 16: the 9B's «… l'istanza di accesso. controllare il calcolo degli interessi
    (appunto: sentire il consulente tecnico)», the first paragraph's note taken for the form; «… ==__(verificare la
    notifica alla controparte)__== (appunto: verificare la notifica alla controparte)») or away from the passage the
    request puts it after (penale_impresa: «… rimasta inevasa. Riferimento PRATICA-920-54. (appunto: …)»); else None."""
    like_others = _LIKE_OTHERS.search(request)
    if name not in WRITES_TEXT or not (like_others or _IN_BRACKETS.search(request)):
        return None
    if not (asked := _NEW_NOTE.search(request)) or not (note := asked[1].strip().rstrip(".")):
        return None
    current = apply(document, calls)
    old = {(p, b): text_of(block) for p, b, block in document_blocks(current)}
    after = apply(current, [Call(name, args, {"ok": True})])
    written = [(old.get((p, b), ""), text) for p, b, block in document_blocks(after)
               if note in (text := text_of(block)) and text != old.get((p, b))]
    if not written:
        return None
    was, text = written[0]
    copied = [other for other in _BRACKETED.findall(text) if note not in other and text.count(other) > was.count(other)]
    bracketed = rf"\((?:[^()\n:]{{1,30}}:\s*)?{re.escape(note)}\.?\)"
    passage = next((m[1] for m in _AFTER_PASSAGE.finditer(request) if quote_found(m[1], text_of(current))), "")
    # Held only for a note in brackets where the block carries the passage word for word: a copy with a slip is not
    # refused for its place, and marks between the two are told apart as marks.
    stem, inside = passage.rstrip("."), re.search(bracketed, text)
    problems = [problem for problem, found in (
        ("senza parentesi", not inside),
        ("più di una volta", text.count(note) - was.count(note) > 1),
        ("con segni che la richiesta non chiede", not asks_marks(request)
         and any(text.count(mark) > was.count(mark) for mark in ("==", "__", "**"))),
        (f"insieme a «{copied[0]}», che è un altro appunto del documento" if copied else "", bool(copied)),
        (f"non subito dopo «{passage}», dove la richiesta lo mette",
         bool(inside and stem and stem in text and not re.search(rf"{re.escape(stem)}\.?[\s=_*]*{bracketed}", text))))
        if found]
    if not problems:
        return None
    labels = Counter(_NOTE_LABEL.findall(text_of(current))).most_common(1) if like_others else []
    form = f"({labels[0][0]}: {note})" if labels else f"({note})"
    wrong = ", ".join(problems[:-1]) + (" e " if len(problems) > 1 else "") + problems[-1]
    how = (f"usa replace_text con find «{passage}» e replace «{passage} {form}»" if passage
           else f"scrivi l'appunto come «{form}»")
    asked_as = "tra parentesi, come gli altri appunti del documento" if like_others else "tra parentesi"
    return refusal(f"la richiesta chiede l'appunto «{note}» {asked_as}, e questa chiamata lo scrive {wrong}: {how}, "
                   "senza altro testo.")


# Up to this many characters, the article's block is given back whole as the text to find.
_WHOLE_BLOCK_CHARS = 600


def outside_article(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                    args: dict[str, Any]) -> str | None:
    """The refusal for a replace_text that would change its text outside the articles the request places the edit
    in: replace_text changes every copy in its scope, and the sentence the request quotes from one article can be
    repeated by another (q8_hard articolo: «La stessa frase compare nell'art. 18 come dichiarazione della controparte:
    lì deve restare com'è» - the 9B's calls changed both copies 8 times in 26); else None."""
    if name != "replace_text" or not (find := str(args.get("find") or "")):
        return None
    page, current = args.get("page"), apply(document, calls)
    where, inside = articles.confined(request, current)
    if not where:
        return None
    blocks = {(p, b): block for p, b, block in document_blocks(current) if page is None or str(p) == str(page)}
    hits = [place for place, block in blocks.items() if find in text_of(block)]
    if not (outside := [place for place in hits if place not in inside]):
        return None
    named = ", ".join(f"art. {number}" for number in where)
    copies = ", ".join(f"pagina {p} blocco {b}" for p, b in outside)
    own = [place for place in hits if place in inside]
    text = str(blocks[own[0]].get("text") or "") if own else ""
    if not own:
        how = f"Nell'{named} quel testo non c'è più: la modifica che la richiesta chiede è fatta."
    elif text and len(text) <= _WHOLE_BLOCK_CHARS and sum(text in text_of(b) for b in blocks.values()) == 1:
        # The call to send written out: told only how, the 9B answered that it had made the change and stopped
        # (processuale-articolo on src27).
        how = (f"Cambia solo la copia dell'{named}: usa replace_text con find «{text}» e replace "
               f"«{text.replace(find, str(args.get('replace') or ''))}».")
    else:
        how = (f"Cambia solo la copia dell'{named}: usa update_block su pagina {own[0][0]} blocco {own[0][1]}, con lo "
               "stesso testo e la sola sostituzione richiesta.")
    return refusal(f"«{find}» compare anche in {copies}, fuori dall'{named} dove la richiesta chiede la modifica, e "
                   f"replace_text cambierebbe ogni copia: lascia com'è quella copia. {how}")


def captioned(request: str, name: str, args: dict[str, Any]) -> str | None:
    """The refusal for a placeholder image whose caption is a text the request gives to write: a paragraph it asks for
    is written as one (q8_hard composta: «aggiungi in fondo alla seconda pagina il paragrafo «…»» became an image
    placeholder with that caption); else None."""
    if name != "add_image" or args.get("attachment") or not (caption := collapse(str(args.get("caption") or ""))):
        return None
    if not any(collapse(quote) == caption for quote in quoted_to_write(request)):
        return None
    return refusal(f"«{caption}» è un testo che la richiesta chiede di scrivere, non la didascalia di un'immagine: "
                   "scrivilo come paragrafo con insert_block, nel punto che la richiesta indica.")


# A request that marks text the document holds - highlights, underlines, bold, italics - and edits nothing else; a
# part of a line, when it marks notes, words in brackets, a phrase or the words it quotes.
_MARK_VERB = r"\b(?:evidenzi|sottoline|grassett|corsiv)\w*"
_PART = r"«|\b(?:parentesi|appunt\w*|annotazion\w*|note|parol[ae]|fras[ei]|pass[oi])\b"
_MARKED_TEXT = re.compile(rf"(?is){_MARK_VERB}.{{0,120}}?(?:{_PART}|\b(?:testo|righ[ea])\b)")
_MARKED_PART = re.compile(rf"(?is){_MARK_VERB}.{{0,120}}?(?:{_PART})")
_MARK_PHRASE = re.compile(r"(?i)\bmett\w*\s+in\s+(?:evidenza|grassetto|corsivo|risalto)\b")
_OTHER_EDIT = re.compile(rf"(?i)\b(?:{'|'.join(v for v in EDIT_VERBS if v not in ('evidenzia', 'sottolinea'))})"
                         r"(?:l[aoie]|gli|ne)?\b")


def asks_marks(request: str) -> bool:
    """A request that asks for marks on text: highlights, underlines, bold, italics."""
    return bool(re.search(_MARK_VERB, request, re.IGNORECASE) or _MARK_PHRASE.search(request))


# The editor's highlight and underline around a passage, «==…==» and «__…__», either inside the other; a longer
# run of _ is a blank to fill.
_HIGHLIGHTS = tuple(re.compile(rf"(?<!{c}){c}{c}(?![{c}\s])([^\n]+?)(?<![{c}\s]){c}{c}(?!{c})") for c in ("=", "_"))


def unasked_marks(request: str, document: dict[str, Any] | None, name: str, args: dict[str, Any]
                  ) -> tuple[dict[str, Any], list[str]]:
    """The call without the highlights and underlines it puts on text when the request asks for no marks, and a note
    of each passage freed: replacing a clause, the 9B wrote the new sentence as «==…==» (q8_hard concorrenza-articolo
    on src27), a coloured line the lawyer has to take out of the contract. Marks the open document holds stay."""
    if name not in WRITES_TEXT or asks_marks(request):
        return args, []
    held = text_of(document)
    freed: list[str] = []

    def bare(match: re.Match[str]) -> str:
        # «__/__/____» is a date to fill in, not a passage underlined.
        if match[0] in held or not re.search(r"[^\W_]", match[1]):
            return match[0]
        freed.append(f"«{match[0]}» -> «{match[1]}»")
        return match[1]

    def plain(text: str) -> str:
        while (unmarked := _HIGHLIGHTS[1].sub(bare, _HIGHLIGHTS[0].sub(bare, text))) != text:
            text = unmarked
        return text

    if name == "replace_text":
        args = {**args, "replace": plain(str(args.get("replace", "")))}
    else:
        args = walk_text(args, lambda value: plain(value) if isinstance(value, str) else value)
    return args, [f"tolti i segni che la richiesta non chiede: {'; '.join(freed)}"] if freed else []


def marks_only(request: str) -> bool:
    """A request whose only edit is marks on text the document holds: «Evidenzia e sottolinea gli appunti tra
    parentesi», «metti in grassetto la frase «…»»; not «evidenzia i rischi in una nota» nor «evidenzia e sostituisci»."""
    bare = _MARK_PHRASE.sub(" evidenzia ", request)
    return bool(_MARKED_TEXT.search(bare)) and not _OTHER_EDIT.search(bare)


def _as_shown(doc: dict[str, Any] | None, look: bool) -> list[tuple[int, int, str, str, Any]]:
    """(page, block, kind, words as the editor shows them without its marks, style) of every block; kind and style
    only when `look`."""
    return [(p, b, str(block.get("type") or "paragraph") if look else "", collapse(printed_inline(text_of(block))),
             block.get("style") if look else None) for p, b, block in document_blocks(doc)]


def remarked(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
             args: dict[str, Any]) -> str | None:
    """The refusal for a call that, asked only to mark text, changes more than the marks: a word, a bracket, a block -
    or, when the marks are for part of a line, the block's kind or colour (q8_hard appunti: the 9B's «(appunto:
    ==__(verificare la data del sopralluogo)__==)», a bracket pair added; the boxes and coloured blocks reported in use
    for notes to highlight); else None. «Metti in grassetto il testo del secondo paragrafo» may style the block."""
    if name not in EDITS_OPEN or not marks_only(request):
        return None
    look = bool(_MARKED_PART.search(_MARK_PHRASE.sub(" evidenzia ", request)))
    before = _as_shown(apply(document, calls), look)
    after = _as_shown(apply(document, [*calls, Call(name, args, {"ok": True})]), look)
    if before == after:
        return None
    if len(before) != len(after):
        change = "aggiunge o toglie blocchi"
    else:
        (p, b, kind, text, _), (_, _, new_kind, new_text, _) = next(
            (old, new) for old, new in zip(before, after) if old != new)
        change = (f"fa di pagina {p} blocco {b} un {KIND_NAMES.get(new_kind, new_kind)}" if new_kind != kind
                  else f"a pagina {p} blocco {b} cambia il testo da «{text}» a «{new_text}»" if new_text != text
                  else f"cambia colore o stile a pagina {p} blocco {b}")
    return refusal(f"la richiesta chiede solo di segnare il testo, e questa chiamata {change}. Parole, parentesi, blocchi "
                   "e colori restano come sono: rimanda la chiamata con il testo identico e i soli segni attorno al passo "
                   "esatto, ==…== per evidenziare, __…__ per sottolineare, **…** per il grassetto, *…* per il corsivo, "
                   "combinati se la richiesta ne chiede più d'uno (==__…__==).")


_FIRST_PAGE_ONLY = re.compile(r"(?i)\b(?:sol(?:o|tanto)|unicamente|esclusivamente)\s+(?:sul|nel|in)(?:la)?\s+prima\s+"
                              r"pagina\b|\bsulla\s+sola\s+prima\s+pagina\b")
_OTHER_PAGES = re.compile(r"(?i)\b(?:altre\s+pagine|pagine\s+(?:successive|seguenti)|dalla\s+seconda)\b")
_REGION_WORDS = {"header": re.compile(r"(?i)\b(?:carta\s+intestata|intestazione)\b"),
                 "footer": re.compile(r"(?i)\b(?:pi[eè]\s+di\s+pagina|in\s+fondo|numer\w*\s+(?:di|delle)\s+pagin\w*)")}


def _first_page_only(request: str) -> set[str]:
    """The regions the request asks on the first page only ("la carta intestata solo sulla prima pagina"): each such
    phrase restricts the region named nearest to it in its sentence. None when the request also says what the other
    pages show."""
    if _OTHER_PAGES.search(request):
        return set()
    out = set()
    for sentence in re.split(r"[.;!?\n]\s+", request):
        for only in _FIRST_PAGE_ONLY.finditer(sentence):
            named = [(min(abs(m.start() - only.end()), abs(only.start() - m.end())), slot)
                     for slot, words in _REGION_WORDS.items() for m in words.finditer(sentence)]
            if named:
                out.add(min(named)[1])
    return out


def region_problem(request: str, name: str, args: dict[str, Any]) -> str | None:
    """The refusal for a set_header_footer call that would not show what the request asks: text sent with reset or
    remove (the app applies those and drops the text), or a region of every page the request asks on the first page
    only; else None. A page number or total written as a figure the server rewrites itself (shapes.py)."""
    if name != "set_header_footer":
        return None
    for flag, effect in (("reset", "la riporta alla base"), ("remove", "la lascia vuota")):
        if args.get(flag) is True and (sent := [k for k in (*REGION_SIDES, "style", "line", "logo") if args.get(k)]):
            return refusal(f"{flag}: true {effect} e scarta {', '.join(sent)}: questa chiamata non scriverebbe nulla. "
                           f"Rimandala senza {flag}, con i lati da scrivere (\"\" svuota un lato).")
    slot = args.get("region")
    if slot in _REGION_WORDS and slot in _first_page_only(request) and any(args.get(s) for s in REGION_SIDES):
        what, first = ("l'intestazione", "firstHeader") if slot == "header" else ("il piè di pagina", "firstFooter")
        return refusal(f"la richiesta chiede {what} solo sulla prima pagina, e region {slot} vale per ogni pagina: "
                       f"rimanda la stessa chiamata con region {first}.")
    return None


_REWRITE =re.compile(r"(?i)\briscriv\w*\s+(?:\w+\s+){0,3}(?:da\s+capo|da\s+zero|interamente|tutt[oa])|"
                      r"\brifa(?:i|re|ccia)\b|\bda\s+zero\b|\bnuovo\s+documento\b|\bricomincia\w*")


def replaces_document(prompt: str, document: dict[str, Any] | None, name: str) -> str | None:
    """The refusal for create_document over the open document in a critique turn, else None: the fix becomes a
    one-page document and the rest of the work is lost."""
    if name != "create_document" or not located(document) or _REWRITE.search(prompt):
        return None
    pages = len(document.get("pages") or [])
    return refusal(f"create_document sostituirebbe l'intero documento aperto ({pages} pagine) con uno "
            f"nuovo, perdendo tutto ciò che non riscrivi. Correggi i punti nel documento esistente con update_block, "
            f"insert_block, remove_block o add_page.")


def open_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [p for p in points if p["status"] in ("open", "partial")]


def retry_note(points: list[dict[str, Any]], final: dict[str, Any] | None = None) -> str:
    lines = ["CONTROLLO DELLA CRITICA sul documento - questi punti NON risultano corretti nel documento, "
             "qualunque cosa dica la risposta:"]
    for i, point in enumerate(points, 1):
        if point["status"] not in ("open", "partial"):
            continue
        line = f"{i}. {point['problem']} → {point['fix']}"
        if point.get("left"):
            line += " Ancora scritto: " + "; ".join(f"«{q}» ({_places(w)})" for q, w in point["left"])
        elif point.get("evidence"):
            line += f" Ora il documento dice: «{point['evidence']}»"
        lines.append(line)
    blocks = sorted({place for p in points if p["status"] in ("open", "partial") for _, where in p.get("left", [])
                     for place in where})
    if blocks:
        current = {(p, b): text for p, b, text in located(final)}
        lines.append("Blocchi da rifare, come sono ORA nel documento (numerazione attuale):")
        lines += [f"- pagina {p}, blocco {b}: «{current.get((p, b), '')[:600]}»" for p, b in blocks]
        lines.append("Per ciascuno usa update_block con quella pagina e quel blocco e il testo nuovo COMPLETO, scritto "
                     "da capo secondo le correzioni (non ricopiare le frasi sbagliate), oppure remove_block se secondo "
                     "la critica quel testo non deve esserci; non usare replace_text su frasi che non sono qui sopra. "
                     "Se togli più blocchi della stessa pagina, parti dal numero più alto.")
    lines.append("Riesamina ogni punto sulla fonte (la sentenza, la sua matrice se c'è), senza assumere come "
                 "corrette le formulazioni precedenti: ciò che attribuisci alla Corte deve essere nel passo che citi, "
                 "ciò che sostieni tu va scritto come tesi. Correggili ora con gli strumenti. Non dire che sono già "
                 "corretti; alla fine riepiloga in 1-3 frasi solo ciò che hai cambiato.")
    return system_note(*lines)


_SHOWN = {"fixed": "Corretto", "partial": "Corretto solo in parte", "open": "Non corretto",
          "unknown": "Da verificare a mano"}


def report(points: list[dict[str, Any]]) -> str:
    """The server's own account of the critique, after the reply: what the document says, not what was claimed."""
    lines = ["\n\n**Verifica dei punti della critica** (controllo sul documento, non sulla risposta):"]
    for i, point in enumerate(points, 1):
        line = f"{i}. **{_SHOWN[point['status']]}** - {point['problem']}"
        if point["status"] in ("open", "partial") and point.get("left"):
            line += " — resta: " + "; ".join(f"«{q}» ({_places(w)})" for q, w in point["left"][:3])
        elif point.get("evidence"):
            line += f" — il documento ora dice: «{point['evidence'][:200]}»"
        lines.append(line)
    return "\n".join(lines)


_EDITED = (r"modificat|aggiornat|corrett|inserit|aggiunt|eliminat|rimoss|sostituit|riscritt|integrat|completat|"
           r"rivist|ampliat|apportat|compilat")
_CREATED = r"creat|redatt|preparat|predispost|scritt|stilat|elaborat|impostat"
_CLAIMS_EDIT = re.compile(rf"(?i)\b(?:ho|abbiamo|è\s+stat[oa]|sono\s+stat[ie])\s+(?:\w+\s+){{0,2}}?(?:{_EDITED})[oaie]\b")
_ALREADY = re.compile(r"(?i)\bgià\s+(?:\w+\s+)?(?:corrett|conform|in\s+linea|aggiornat|adeguat|"
                      r"coerent|allineat)\w*|non\s+(?:richiede|richiedono|necessita|necessitano|serv\w+)\s+"
                      r"(?:alcuna\s+|ulteriori\s+)?modific\w*")
_QUOTED = re.compile(r"«[^»]{8,}»|\"[^\"]{8,}\"|“[^”]{8,}”")
_PLACE = re.compile(r"(?i)\bblocc\w*\s+(\d+)\s*(?:·|,|della|di|in|a)?\s*(?:pag(?:ina|\.)?)\s*(\d+)|"
                    r"\bpag(?:ina|\.)\s*(\d+)\s*(?:·|,|-)?\s*(?:al\s+|il\s+)?blocc\w*\s+(\d+)|"
                    r"\bparagraf\w*\s+(\d+)\s+(?:della|di)\s+pag(?:ina|\.)\s*(\d+)")


_PROMISES = re.compile(r"(?i)\b(?:procedo|procediamo|passo|passiamo)\s+(?:ora\s+)?(?:ad?|con)\s+(?:l['’]\s*)?"
                       r"(?:aggiun|scriv|complet|inser|redig|svilupp|stesura|aggiorn)\w*|"
                       r"\b(?:aggiunger|scriver|completer|inserir|redigerò|svilupper)[òo]\b|"
                       r"\bnel(?:la)?\s+prossim[oa]\s+(?:passaggio|pagina|messaggio|fase)")
_OFFER = re.compile(r"(?i)\bse\s+(?:vuoi|desideri|preferisci|lo\s+ritieni|ritieni|serve)|\bposso\b|\bvuoi\s+che\b")


def edit_claims(reply: str) -> list[str]:
    """Affirmative action clauses only; a chat correction is not an executor receipt.

    This is a conservative language heuristic, never authorization to mutate a document.
    Clause boundaries prevent a negation from hiding a subsequent affirmative claim.
    """
    claims = []
    for clause in re.split(r"[.;!?\n]|,\s*(?:ma|però|tuttavia|senza)\b", reply, flags=re.IGNORECASE):
        for match in _CLAIMS_EDIT.finditer(clause):
            prefix = clause[:match.start()]
            if re.search(r"(?i)\bnon\s+(?:(?:lo|l'ho|mai|ancora)\s+)?$", prefix):
                continue
            if re.search(r"(?i)\bnon\b", match.group()):
                continue
            target = clause[match.end():]
            if match.group().lower().endswith("completato") and re.match(
                    r"(?i)\s+(?:quanto richiesto|la risposta|il riepilogo|(?:il|un) (?:ri)?controllo|la verifica)\b", target):
                continue
            if re.search(r"(?i)\b(?:nella|della|alla)\s+(?:mia\s+)?risposta\b|\bin\s+chat\b", target):
                continue
            claims.append(clause)
    return claims


def receipt(reply: str, written: str) -> bool:
    """Whether a reply that claims an edit restates edits the run made: it quotes what was written, and the run's
    calls wrote every text it quotes. Told once that no correction followed a review, the repair writer answered «è
    stata aggiunta la frase "Il rinnovo è disciplinato dall'Art. 13."» - the first pass, true - and the run ended
    partial with the article right (long_chat, phase A 28-11: Gemma 4 12B writing, Spark-X2.5-4B reviewing and
    repairing)."""
    quoted = [m.group()[1:-1] for m in _QUOTED.finditer(reply)]
    return bool(quoted) and all(quote_found(q, written) for q in quoted)


_CLAIMS_DONE = re.compile(rf"(?i)\b(?:ho|abbiamo|è\s+stat[oa]|sono\s+stat[ie])\s+(?:\w+\s+){{0,2}}?(?:{_CREATED})[oaie]\b"
                          rf"|^\s*(?:{_EDITED}|{_CREATED})[oaie]\b|\b(?:è|sono)\s+(?:ora\s+)?pront[oaie]\b")


def work_claims(note: str) -> list[str]:
    """The clauses of a working note that report work as done: edited, created or ready, with or without its
    auxiliary ("Aggiunto paragrafo su..."). A note is written before any tool runs, so what it reports as done is a
    receipt no tool gave, and the step that reads it reports it too."""
    done = [clause for clause in re.split(r"[.;!?\n]", note)
            if (m := _CLAIMS_DONE.search(clause)) and not re.search(r"(?i)\bnon\s+(?:\w+\s+)?$", clause[:m.start()])]
    return edit_claims(note) + done


# What the editing tools can do the intake has judged (capability.py), and a tool answers for itself when called. A
# working note is written on the materials before any tool runs: a verdict of its on the tools is not its to give, and
# read back it stops the step from trying (run_evals fix13 stile_documento: "la richiesta di formattazione non può
# essere applicata tramite gli strumenti di modifica del testo disponibili", and the step said so instead of calling
# set_style). The law's instruments ("gli strumenti di tutela disponibili") are not the editor's.
_TOOLS = re.compile(r"(?i)\bstrumenti\s+(?:disponibili|a\s+(?:mia\s+)?disposizione|di\s+(?:modifica|formattazione|"
                    r"editing|impaginazione))\b|\b(?:editor|software)\s+di\s+(?:testo|elaborazione)")
_CANNOT = re.compile(r"(?i)\bnon\s+(?:\w+\s+){0,2}?(?:può|possono|posso|è\s+possibile|consent|support|gestisc|permett)")


def tool_claims(note: str) -> list[str]:
    """The clauses of a working note that say what the editing tools cannot do."""
    return [clause for clause in re.split(r"[.;!?\n]", note) if _TOOLS.search(clause) and _CANNOT.search(clause)]


def _touched(calls: list[Call]) -> tuple[set[tuple[int, int]], set[int], bool]:
    blocks: set[tuple[int, int]] = set()
    pages: set[int] = set()
    everywhere = False
    for call in calls:
        tool = BY_NAME.get(call.name)
        if not call.ok or tool is None:
            continue
        page = call.args.get("page")
        if tool.edits == "block" and isinstance(page, int):
            blocks.add((page, call.args.get("block")))
        elif tool.edits == "page" and isinstance(page, int):
            pages.add(page)
        elif tool.edits in ("pages", "new"):
            everywhere = True
    return blocks, pages, everywhere


def claims_note(reply: str, calls: list[Call], has_document: bool, written: str = "") -> str | None:
    """One instruction when the reply describes edits the calls do not show, else None. `written` is the text of
    the document as the run leaves it."""
    return claims_problems_note(claim_problems(reply, calls, has_document, written))


MEMO_CHARS, MEMO_SENTENCES = 1200, 3


def memo_in_chat(reply: str, written: str) -> bool:
    """The memo written in the chat, the document (`written`) left with its introduction."""
    return len(reply) > MEMO_CHARS and sum(
        len(s.split()) >= 15 and not quote_found(s, written) for s in sentences(reply)) >= MEMO_SENTENCES


def claim_problems(reply: str, calls: list[Call], has_document: bool, written: str = "",
                   unread: str | None = None) -> dict[str, str]:
    """What the reply says that the calls do not show, by the name the run log records it under."""
    if not reply.strip():
        return {}
    writes = edits(calls)
    problems: dict[str, str] = {}
    if writes and memo_in_chat(reply if unread is None else unread, written):
        problems["memo_in_chat"] = ("hai scritto nella risposta parti dell'elaborato che nel documento non ci sono: "
                                    "mettile nel documento con gli strumenti (add_page o update_block) e in chat lascia "
                                    "solo un riepilogo di 1-3 frasi")
    affirmative = edit_claims(reply)
    if affirmative and not writes and has_document:
        problems["no_edit"] = ("la risposta dice che il documento è stato modificato, ma in questo turno non è stata "
                               "applicata nessuna modifica")
    blocks, pages, everywhere = _touched(calls)
    if writes and not everywhere:
        missing = []
        for sentence in affirmative:
            for m in _PLACE.finditer(sentence):
                block, page = (int(m[1]), int(m[2])) if m[1] else (int(m[4]), int(m[3])) if m[3] else (int(m[5]), int(m[6]))
                if (page, block) not in blocks and page not in pages:
                    missing.append(f"blocco {block} di pagina {page}")
        if missing:
            problems["wrong_place"] = ("la risposta dice di aver modificato " + ", ".join(dict.fromkeys(missing))
                                       + ", ma nessuna chiamata di questo turno l'ha toccato")
    if has_document and any(_ALREADY.search(s) and not _QUOTED.search(s) for s in sentences(reply)):
        problems["already"] = ("la risposta dice che alcune parti sono già corrette senza mostrarle: rileggi nel "
                               "DOCUMENTO il loro testo attuale; se contiene ancora l'errore segnalato correggilo con "
                               "gli strumenti, altrimenti riporta tra virgolette la frase attuale che lo dimostra")
    if promised := next((s.strip() for s in sentences(reply) if _PROMISES.search(s) and not _OFFER.search(s)),
                        None):
        problems["promised"] = (f"la risposta annuncia un lavoro che non hai ancora fatto («{promised[:160]}»): fallo "
                                f"ora con gli strumenti, senza chiedere conferma")
    return problems


def claims_problems_note(problems: dict[str, str]) -> str | None:
    if not problems:
        return None
    return system_note("CONTROLLO DELLA RISPOSTA - " + "; ".join(problems.values()) +
                       ". Correggi le affermazioni inesatte nella risposta. Questo controllo non autorizza "
                       "nuove modifiche al documento: resta entro l'incarico dell'utente.")
