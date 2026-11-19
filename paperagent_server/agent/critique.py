"""What a turn really changed, and whether the lawyer's critique was really addressed.

A lawyer's critique of a draft ("the €800,000 is a confisca, not damages; the conclusions still ask to annul the
judgment") was answered three times with "corrected" while the document kept the error: the model rewrote one
block, declared the others "already correct" and described changes it never made. The reply is the model's
account; the document is the fact. So:

- the critique is split into checkable points before any edit, each with the sentences of the current document
  that carry the error, located by page and block, and given to the model as a list to work through;
- when the model stops, the document as the run left it (the request's document with every applied call
  replayed) is checked point by point: an erroneous sentence still there is an open point, whatever the reply
  says; a point whose sentence is gone is verified by a second, schema-constrained reading, because a placeholder
  in place of a wrongly qualified amount is not a correction. Open points go back to the model once; the lawyer
  then gets the server's own table, not the model's claim;
- on any turn, a reply that claims edits the calls do not show ("I updated block 2 of page 3", "the rest is
  already correct" without quoting it) gets one more step to do the work or say what it did.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from ..docsim import DocSim
from ..kit.lexicon import ITALIAN_STOPWORDS
from ..kit.rules import refusal, system_note
from ..kit.textmatch import collapse, fold, quote_found, sentences
from ..tools import BY_NAME, EDITS_OPEN, MUTATING
from .checks import Call, document_blocks, edits, text_of

MAX_POINTS = 8
CHECKLIST_MAX_TOKENS = 2000
VERIFY_MAX_TOKENS = 1600
_BLOCK_CHARS = 1200
_DOCUMENT_CHARS = 16_000

# -- the document as the run left it ----------------------------------------------------------------------------


def apply(document: dict[str, Any] | None, calls: list[Call]) -> dict[str, Any] | None:
    """The request's document with this run's applied calls replayed, as the app applied them: by the app's own
    rules (docsim, pinned to the app by the shared tool cases), so the block numbers the critique reports are
    the ones the model's next call will use. Calls the app refused change nothing; every image it added was
    found in the session."""
    sim = DocSim(document if isinstance(document, dict) else None, attachment=lambda name: True)
    for call in calls:
        if call.ok and call.name in MUTATING:
            sim.execute(call.name, call.args or {})
    return sim.doc


def located(doc: dict[str, Any] | None) -> list[tuple[int, int, str]]:
    """(page, block, text) for every block with text, numbered as the tools number them."""
    return [(p, b, text) for p, b, block in document_blocks(doc) if (text := collapse(text_of(block)))]


def numbered(blocks: list[tuple[int, int, str]]) -> str:
    out: list[str] = []
    used = 0
    for p, b, text in blocks:
        line = f"[pagina {p}, blocco {b}] {text[:_BLOCK_CHARS]}"
        if used + len(line) > _DOCUMENT_CHARS:
            out.append("[… il resto del documento è omesso]")
            break
        out.append(line)
        used += len(line)
    return "\n".join(out)


def _where(quote: str, blocks: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    return [(p, b) for p, b, text in blocks if quote_found(quote, text)]


# -- is this a critique? ------------------------------------------------------------------------------------------

_FAULTS = re.compile(
    r"(?i)\berror[ei]\b|\berrat[oaie]\b|\bsbagliat\w*|\binvertit\w*|\binventat\w*|\bfals[oaie]\b|contraddi\w*|"
    r"incompatibil\w*|non\s+corrispond\w*|\bripet\w*\s+(?:\w+\s+)?(?:\d+|due|tre|quattro|più)\s+volte|"
    r"\bripetizion\w*|hai\s+dichiarato|dichiar\w*\s+di\s+aver|non\s+hai\s+(?:corrett|modificat|recepit|integrat|"
    r"incorporat|toccat|cambiat)\w*|ancora\s+(?:presente|present[ei]|contiene|scritt\w*|l['’]errore)|"
    r"resta(?:no)?\s+(?:ancora|invariat\w*)|va(?:nno)?\s+(?:corrett|rivist|riscritt|tolt|eliminat)\w*|"
    r"da\s+correggere|\bcritic\w*|\bcontestazion\w*|non\s+recepit\w*|\bimprecis\w*|\bfuorviant\w*|"
    r"non\s+(?:è|e'|sono)\s+(?:corrett|vero|ver[ie]\b)")
# "Finisci il lavoro e correggi gli errori elencati": the critique is the lawyer's previous message.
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


# -- the checklist ------------------------------------------------------------------------------------------------

CHECKLIST_SYSTEM = """Sei un avvocato revisore. L'avvocato ha criticato un documento redatto dallo studio. \
Scomponi la critica in punti distinti e verificabili sul documento (al massimo 8), nell'ordine della critica.

Per ogni punto:
- problema: l'errore, in una frase, con le parole dell'avvocato.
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


# -- the verification ---------------------------------------------------------------------------------------------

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
        elif status == "fixed" and not shown:
            status = "unknown"
        elif status in ("open", "partial") and evidence and not shown:
            status = "unknown"  # the "error that remains" is not in the document
        elif status in ("open", "partial") and not shown and point["quotes"]:
            status = "unknown"  # the wrong sentences are gone and the reading names nothing that remains
        point["status"] = status
        point["evidence"] = evidence if shown else ""
    return points


# A word of four letters or more, not a function word nor cut by an apostrophe ("dell'"), or a number of three
# digits or more ("12.400" read as 12400), that the request shares with one block of the document alone: it names
# that block (rfc/046 D2).
_NAMING = re.compile(r"\d{1,3}(?:\.\d{3})+|\d{3,}|[^\W\d_]{4,}(?!['’])")


def _naming(text: str) -> set[str]:
    return {token.replace(".", "") for token in _NAMING.findall(text.lower())} - ITALIAN_STOPWORDS


def beyond_request(request: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                   args: dict[str, Any]) -> list[tuple[int, int]]:
    """The blocks of the request's document that this call changes and the request does not name, in a run that
    changes a block the request does name (rfc/046 D2), numbered as before the call. A block is named by a word or
    a number of the request no other block holds; it is changed when its text is no longer in the document - blocks
    are compared, never phrases. Empty when the request names no block, or the run changes none it names."""
    if name not in EDITS_OPEN:
        return []
    original = located(apply(document, []))  # as the app holds it: a table's caption comes after its rows
    held = [_naming(text) for _, _, text in original]
    seen = Counter(token for tokens in held for token in tokens)
    asked = {token for token in _naming(request) if seen[token] == 1}
    named = Counter(text for (_, _, text), tokens in zip(original, held, strict=True) if tokens & asked)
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


def duplicate_block(document: dict[str, Any] | None, calls: list[Call], name: str,
                    args: dict[str, Any]) -> str | None:
    """The refusal for a block written identical to another block of the document, else None: the critique turn
    that "corrected" a paragraph by copying the one before it."""
    if name not in ("update_block", "insert_block"):
        return None
    content = args.get("content")
    if isinstance(content, dict) and content.get("type") not in (None, "paragraph", "quote", "callout"):
        return None  # tables and lists repeat their labels by design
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


def _shingles(words: list[str]) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


# "Riscrivi da capo", "rifai la memoria": the request asks for a new document.
_REWRITE = re.compile(r"(?i)\briscriv\w*\s+(?:\w+\s+){0,3}(?:da\s+capo|da\s+zero|interamente|tutt[oa])|"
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


# -- the reply against the calls ----------------------------------------------------------------------------------

# "Ho corretto il blocco 2", "è stato aggiornato": not "è stato redatto correttamente".
_CLAIMS_EDIT = re.compile(r"(?i)\b(?:ho|abbiamo|è\s+stat[oa]|sono\s+stat[ie])\s+(?:\w+\s+){0,2}?"
                          r"(?:modificat|aggiornat|corrett|inserit|aggiunt|eliminat|rimoss|sostituit|riscritt|"
                          r"integrat|completat|rivist)[oaie]\b")
_ALREADY = re.compile(r"(?i)\bgià\s+(?:\w+\s+)?(?:corrett|conform|in\s+linea|aggiornat|adeguat|"
                      r"coerent|allineat)\w*|non\s+(?:richiede|richiedono|necessita|necessitano|serv\w+)\s+"
                      r"(?:alcuna\s+|ulteriori\s+)?modific\w*")
_QUOTED = re.compile(r"«[^»]{8,}»|\"[^\"]{8,}\"|“[^”]{8,}”")
_PLACE = re.compile(r"(?i)\bblocc\w*\s+(\d+)\s*(?:·|,|della|di|in|a)?\s*(?:pag(?:ina|\.)?)\s*(\d+)|"
                    r"\bpag(?:ina|\.)\s*(\d+)\s*(?:·|,|-)?\s*(?:al\s+|il\s+)?blocc\w*\s+(\d+)|"
                    r"\bparagraf\w*\s+(\d+)\s+(?:della|di)\s+pag(?:ina|\.)\s*(\d+)")


# "Procediamo ad aggiungere le pagine successive" - and the run ends there.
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
            if re.search(r"(?i)\b(?:nella|della|alla)\s+(?:mia\s+)?risposta\b|\bin\s+chat\b", target):
                continue
            claims.append(clause)
    return claims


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


# Past this length a chat reply with that many long sentences the document does not hold is a memo.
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
    # A repair moves into the document only what the lawyer has not read yet (`unread`, rfc/040).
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
