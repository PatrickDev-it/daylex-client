"""The source matrix of an attached decision, built before anything is written.

The memo on Cass. SU 38343/2014 put in the Court's mouth the thesis it wanted to argue, inverted the ratio and
called the confisca "risarcimento": it wrote before separating what the judgment proves, what it decides and why,
and what the parties argued. The matrix makes that separation first, every entry with its page; the passages of
the ratio and the amounts are checked on the page, and what fails the check is left out.
"""

from __future__ import annotations

import math
import re
from typing import Any

from ..kit.amounts import amounts_in, has_amount, show_amount
from ..kit.textmatch import collapse, quote_found, quoted_span, stems
from ..legal.router import clip
from . import outline
from .analysis import Page

MATRIX_CHARS = 18_000  # of the decision's text the extraction reads
MATRIX_MAX_TOKENS = 3200
NOTE_CHARS = 3800  # of the matrix in the request
VERSION = 4  # part of the cache key: a better extraction replaces the stored ones
BATCHES = 2  # a long decision is read in this many parts at once, one model slot each
# The share of a part's room (1/N) each kind of page may take, so that none crowds the others out.
_OPENING_SHARE = 12  # the first page: who decides, on what
_DISPOSITIVO_SHARE = 6  # the last page, taken from its end
_GROUND_SHARE = 8  # a ground of a party
_DECISIVE_SHARE = 3  # one huge OCR page must not take a whole part
_REQUEST_CHARS = 1500  # of the lawyer's request, enough to tell what counts

# Pages that carry the decision: its reasons, its standard, its figures and its dispositivo.
_DECIDES = re.compile(r"(?i)ratio|principio\s+di\s+diritto|controfattual\w*|nesso|causal\w*|P\.\s?Q\.\s?M|annull\w*|"
                      r"rigett\w*|accogli\w*|confisc\w*|risarc\w*|provvisional\w*|esclu\w*|ritien\w*|osserva|"
                      r"\d{1,3}(?:\.\d{3})+|€|\beuro\b")

SYSTEM = """Sei un avvocato italiano esperto. Prima di scrivere qualsiasi cosa su una sentenza ne costruisci la \
MATRICE: separi ciò che la sentenza accerta, ciò che decide e perché, e ciò che sostenevano le parti.

- fatti_accertati: i fatti che la sentenza dà per provati (accertati dai giudici di merito o dalla Corte): non le \
tesi delle parti, non le critiche alla sentenza impugnata («ha mancato», «ha trascurato», «erroneamente»).
- questione: la questione giuridica che la Corte esamina (una domanda, non una valutazione).
- tesi_delle_parti: ciò che sostenevano ricorrenti, imputati, parti civili, procura: NON è ciò che la Corte decide.
- giudici_di_merito: ciò che avevano ritenuto o deciso i giudici di merito (Tribunale, Corte d'appello o d'assise, \
«la Corte torinese», «la Corte territoriale»), come la sentenza lo riferisce: "giudice" = chi, con le parole della \
sentenza; "passo" = la frase copiata parola per parola. NON è ciò che decide la Corte.
- decisione: che cosa la Corte ha deciso (la holding), nel suo verso esatto: se esclude, scrivi che esclude.
- ratio: PERCHÉ lo ha deciso; "passo" è la frase della sentenza copiata parola per parola (al massimo 35 parole) \
dalla pagina indicata.
- standard: il criterio giuridico applicato (es. giudizio controfattuale, elevata credibilità razionale).
- prove_usate: gli elementi di prova su cui la Corte fonda la conclusione.
- cronologia: le date che contano per la decisione, soprattutto quando il ragionamento dipende dai tempi.
- importi: ogni cifra in euro, con la sua natura giuridica precisa (risarcimento, provvisionale, confisca, somma \
stanziata, spesa, sanzione...), il soggetto a cui si riferisce e il provvedimento che la dispone o la menziona. \
La stessa cifra può comparire con due nature diverse: indicale entrambe.
- dispositivo: che cosa dispone il P.Q.M.
- esiti: le questioni accolte, respinte, non decise o assorbite.

Ogni pagina è intestata "[p. N · PARTE › titolo – chi parla]". Nel FATTO la sentenza RACCONTA il processo: le \
imputazioni, le sentenze di merito, i motivi dei ricorrenti. Ciò che vi leggi va in tesi_delle_parti (con la parte \
che lo sostiene) o in fatti_accertati, MAI in decisione, ratio o standard. Decisione, ratio e standard vengono dal \
DIRITTO e dal P.Q.M.; ma anche nel DIRITTO la Corte riferisce altri: una frase il cui SOGGETTO è «la Corte \
torinese», «la Corte territoriale», «il giudice di merito», «la sentenza impugnata», «il ricorrente», o che comincia \
con «secondo i giudici d'appello», racconta il loro ragionamento: va in giudici_di_merito o in tesi_delle_parti, MAI \
in decisione o ratio. Quando riassumi una frase, CONSERVANE IL SOGGETTO: «la Corte torinese» non diventa «la Corte».
La ratio è il fatto o la ragione CONCRETA su cui la Corte fonda la decisione (date, tempi, cifre, confronti), non una \
formula generale: se la Corte fa un controfattuale, riporta il confronto concreto che usa.
Ogni voce ha la pagina "[p. N]" del testo da cui la prendi. Scrivi solo ciò che è nel testo: se una voce non c'è, \
lasciala vuota. Rispondi solo con il JSON richiesto."""


def _items(props: dict[str, Any], most: int) -> dict[str, Any]:
    return {"type": "array", "maxItems": most, "items": {
        "type": "object", "properties": {**props, "pagina": {"type": "integer", "minimum": 1}},
        "required": [*props, "pagina"]}}


def _text(limit: int = 220) -> dict[str, Any]:
    return {"type": "string", "maxLength": limit}


_FIELDS: dict[str, tuple[dict[str, Any], int]] = {
    "fatti_accertati": ({"fatto": _text()}, 6),
    "questione": ({"questione": _text()}, 3),
    "tesi_delle_parti": ({"parte": _text(60), "tesi": _text()}, 4),
    "giudici_di_merito": ({"giudice": _text(80), "valutazione": _text(), "passo": _text(260)}, 4),
    "decisione": ({"decisione": _text()}, 4),
    "ratio": ({"perche": _text(), "passo": _text(260)}, 4),
    "standard": ({"standard": _text(160)}, 3),
    "prove_usate": ({"prova": _text(160)}, 5),
    "cronologia": ({"data": _text(40), "evento": _text(160)}, 8),
    "importi": ({"importo": _text(40), "natura": _text(120), "soggetto": _text(100), "provvedimento": _text(120)}, 6),
    "dispositivo": ({"disposizione": _text()}, 3),
    "esiti": ({"questione": _text(160), "esito": {"type": "string", "enum": [
        "accolta", "respinta", "non decisa", "assorbita", "inammissibile"]}}, 5),
}


def schema() -> dict[str, Any]:
    return {"type": "object", "properties": {k: _items(p, n) for k, (p, n) in _FIELDS.items()},
            "required": list(_FIELDS)}


def ranked(own: list[tuple[int, str]], prompt: str) -> list[int]:
    """The pages by how much of the request they carry: rare words of the request weigh most (on a 136-page
    judgment "sentenza" is everywhere, "controfattuale" on a dozen pages), then the words that decide."""
    words = set(stems(prompt))
    lows = {page: text.lower() for page, text in own}
    count = len(own)
    idf = {w: math.log((count + 1) / (d + 1)) for w in words if (d := sum(w in t for t in lows.values()))}
    weight = {page: sum(v for w, v in idf.items() if w in lows[page]) + 0.3 * len(_DECIDES.findall(text))
              for page, text in own}
    return sorted(weight, key=lambda p: -weight[p])


def batches(pages: list[Page], index: int, prompt: str, limit: int = MATRIX_CHARS, count: int = BATCHES,
            secs: list[outline.Section] | None = None) -> list[list[tuple[int, str]]]:
    """The decision's pages the extraction reads, in parts read at once: all of it when it fits; else the
    opening (who decides, on what), the dispositivo and the pages where the Court decides, the request's first,
    with the parties' grounds closest to the request beside them. Without a map of the decision, its pages by
    the request's words."""
    own = [(page, text) for i, _, page, text in pages if i == index and text.strip()]
    if sum(len(t) for _, t in own) <= limit:
        return [own] if own else []
    secs = secs if secs is not None else outline.sections(own)
    court = outline.court_pages(secs, own) if secs else set()
    texts = dict(own)
    order = ranked(own, prompt)
    first, last = own[0][0], own[-1][0]
    # The opening and the dispositivo are short reads; the reasons get the room.
    fixed = [(first, texts[first][:limit // _OPENING_SHARE]), (last, texts[last][-limit // _DISPOSITIVO_SHARE:])]
    if court:
        decides = [p for p in order if p in court and p not in (first, last)]
        grounds = [p for p in order if p not in court and p not in (first, last)][:count]
    else:
        decides, grounds = [p for p in order if p not in (first, last)], []
    # A reasoning runs over the page break: the page after the most decisive one comes right after it (Cass. SU
    # 38343/2014 sets the Terni times on p. 64 and concludes «Manca la connessione causale» on p. 65). One page:
    # the next of every decisive page would push out the others (p. 57, «La pronunzia è vulnerabile»).
    for page in decides[:1]:
        after = page + 1
        if after in texts and after != last and (not court or after in court):
            if after in decides:
                decides.remove(after)
            decides.insert(decides.index(page) + 1, after)
    parts: list[dict[int, str]] = [{} for _ in range(count)]
    used = [0] * count
    for page, text in fixed:
        parts[0][page] = text
        used[0] += len(text)
    for n, page in enumerate(grounds):  # one ground of a party per part, for its theses
        text = texts[page][:limit // _GROUND_SHARE]
        parts[n % count][page] = text
        used[n % count] += len(text)
    for page in decides:
        text = texts[page][:limit // _DECISIVE_SHARE]
        # A page read beside the one before it, where it can: one extraction reads the whole reasoning.
        before = [k for k in range(count) if page - 1 in parts[k] and used[k] + len(text) <= limit]
        part = before[0] if before else min(range(count), key=lambda k: used[k])
        if used[part] + len(text) > limit:
            continue
        parts[part][page] = text
        used[part] += len(text)
    return [sorted(p.items()) for p in parts if p]


def material(pages: list[Page], index: int, prompt: str, limit: int = MATRIX_CHARS) -> list[tuple[int, str]]:
    """All the pages the extraction reads, in one list."""
    return sorted(p for part in batches(pages, index, prompt, limit) for p in part)


def messages(label: str, chosen: list[tuple[int, str]], prompt: str,
             secs: list[outline.Section] | None = None) -> list[dict[str, str]]:
    def head(page: int, body: str) -> str:
        voice = outline.passage_label(secs, page, body) if secs else ""
        return f"[p. {page} · {voice}]" if voice else f"[p. {page}]"

    text = "\n\n".join(f"{head(page, body)}\n{body}" for page, body in chosen)
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"SENTENZA {label}:\n{text}\n\nPER QUESTA RICHIESTA DELL'AVVOCATO (solo "
                                        f"per sapere che cosa conta; la matrice viene dalla sentenza):\n{prompt[:_REQUEST_CHARS]}"}]


def _near(pages: dict[int, str], page: int) -> str:
    return "\n".join(pages[p] for p in (page - 1, page, page + 1) if p in pages)


_COURT_ONLY = ("decisione", "ratio", "standard", "dispositivo", "esiti")
# What each entry says, beside who says it and where: "ratio" -> "perche", "tesi_delle_parti" -> "tesi".
_MAIN = {**{key: next(iter(props)) for key, (props, _) in _FIELDS.items()},
         "tesi_delle_parti": "tesi", "giudici_di_merito": "valutazione", "cronologia": "evento"}

# A judge's work judged: what a ground says of the decision below ("la Corte di merito ha mancato di trarre le
# inferenze", "ha erroneamente escluso"). Neither a fact the decision proves nor a question it examines.
_A_JUDGE = re.compile(r"(?i)\b(?:corte|giudic\w*|tribunale|sentenz\w*|pronunci\w*|pronunzi\w*|decisione|c\.\s?t\.\s?r)")
_EVALUATES = re.compile(
    r"(?i)\b(?:ha|hanno|aveva|avevano|avrebbe|avrebbero)\s+(?:\w+\s+)?(?:mancato|trascurato|ignorato|travisato|"
    r"frainteso|omesso\s+di\s+(?:considerare|valutare|motivare|esaminare))\b|"
    r"\bnon\s+(?:ha|hanno|aveva|avevano|avrebbe)\s+(?:\w+\s+)?(?:considerato|valutato|tenuto\s+conto|esaminato|"
    r"motivato)\b|"
    # A ground's present tense: «la Corte di merito manca di trarne le inferenze», «la pronunzia non considera».
    r"\b(?:manca|mancano)\s+di\s+\w|\b(?:trascura|trascurano|ignora|ignorano|travisa|travisano|omette|omettono)\b|"
    r"\bnon\s+(?:\w+\s+)?(?:considera|considerano|valuta|valutano|esamina|esaminano|motiva|motivano|"
    r"tiene\s+conto|tengono\s+conto)\b|\bsi\s+contraddic\w*|\berroneament\w*|\btravis\w*|\billogic\w*")


def _judges_a_judge(text: str) -> bool:
    return bool(_A_JUDGE.search(text) and _EVALUATES.search(text))


def _party_ground(secs: list[outline.Section] | None, anchor: outline.Anchor) -> outline.Section | None:
    """The party's ground the entry's sentence sits in. There the party speaks, also when the subject is the
    judge below: «La Corte di merito manca di trarne le inferenze» (p. 30, ricorso di C.C.) is the ricorrente's
    criticism, not the merit court's reasoning."""
    if not secs or anchor.share < outline.ANCHORED:
        return None
    section = outline.voice_at(secs, anchor.page, anchor.offset)
    if section is None or outline.is_court(section) or not section.voice.startswith(outline.PARTY_VOICE):
        return None
    return section


def _said_by(text: str, anchor: outline.Anchor, secs: list[outline.Section] | None = None) -> outline.Speaker | None:
    """Whose act or thesis the entry reports: read on the decision's sentence it comes from, when found (the
    model's paraphrase may have dropped the subject: «La Corte ipotizza» for «La Corte torinese ipotizza»).
    With the decision's map, a sentence inside a party's ground is that party's, whatever its subject."""
    if ground := _party_ground(secs, anchor):
        return outline.Speaker(outline.PARTY_VOICE, ground.voice)
    if anchor.share >= outline.ANCHORED:
        return outline.speaker_of(anchor.sentence, text)
    return outline.speaker(text)


def _by(who: str) -> str:
    """«la Corte torinese» -> «dalla Corte torinese»."""
    for article, joined in (("la ", "dalla "), ("il ", "dal "), ("lo ", "dallo "), ("i ", "dai "), ("gli ", "dagli "),
                            ("le ", "dalle "), ("l'", "dall'"), ("l’", "dall’")):
        if who.lower().startswith(article):
            return joined + who[len(article):]
    return f"da {who}"


def _with_subject(text: str, who: str) -> str:
    """The entry with the subject its sentence has: «La Corte ipotizza» -> «La Corte torinese ipotizza»."""
    if outline.names_judge(text[:80]):
        return text
    subject = who[:1].upper() + who[1:]
    generic = re.match(r"(?i)(?:la|questa)\s+(?:corte|sentenza|pronunzia|pronuncia)\b", text)
    return subject + text[generic.end():] if generic else f"{subject}: {text}"


def _fonte(fact: str, anchor: outline.Anchor, secs: list[outline.Section] | None, pages: dict[int, str],
           court: set[int] | None) -> str:
    """Where a fact is found as a fact: who states it on the page it was read on; read in a party's ground,
    whether the Court says it too on the pages read."""
    if not secs or anchor.share < outline.ANCHORED:
        return "letto nella sentenza (passo non individuato)"
    section = outline.voice_at(secs, anchor.page, anchor.offset)
    if outline.is_court(section):
        return "dove parla la Corte"
    voice = section.voice if section else ""
    if voice.startswith(outline.MERITS_VOICE):
        return f"accertato dal {voice}"
    if section is not None and section.part == outline.FACT and voice.startswith(outline.PARTY_VOICE):
        for page in sorted(court or ()):
            if page != anchor.page and outline.anchor(fact, {page: pages[page]}, page, (0,)).share >= outline.ANCHORED:
                return f"riferito da: {voice}; riscontrato dove parla la Corte (p. {page})"
        return f"riferito da: {voice}; non riscontrato dove parla la Corte"
    return voice or "letto nella sentenza"


def _to_merits(out: dict[str, list[dict[str, Any]]], giudice: str, valutazione: str, passo: str, page: int) -> None:
    out["giudici_di_merito"].append({"giudice": giudice, "valutazione": valutazione, "passo": passo, "pagina": page})


def _to_party(out: dict[str, list[dict[str, Any]]], parte: str, tesi: str, page: int) -> None:
    out["tesi_delle_parti"].append({"parte": parte, "tesi": tesi, "pagina": page})


def _checked(key: str, item: dict[str, Any], near: str) -> dict[str, str] | None:
    """The entry's fields on one line each, when the pages near its own carry what it says; else None."""
    values = {k: collapse(str(item.get(k, ""))) for k in _FIELDS[key][0]}
    if not any(values.values()):
        return None
    if key in ("ratio", "giudici_di_merito") and not quote_found(values["passo"], near):
        # A copy with a slip («è agevile agire il controfattuale», Thyssen p. 64) is still the passage:
        # kept in the judgment's words, which the document will quote.
        if not (span := quoted_span(values["passo"], near)):
            return None
        values["passo"] = collapse(span)
    if key == "importi" and not ((found := amounts_in(values["importo"] + " €"))
                                 and all(has_amount(near, a) for a in found)):
        return None
    if key == "cronologia" and (years := re.findall(r"\b(?:19|20)\d{2}\b", values["data"])) \
            and not all(y in near for y in years):
        return None
    return values


def _diverted(out: dict[str, list[dict[str, Any]]], key: str, values: dict[str, str], page: int,
              pages: dict[int, str], secs: list[outline.Section] | None, court: set[int] | None) -> bool:
    """Whether the entry goes to another key (a party's thesis, a reading of the judges below) or nowhere, by who
    speaks in the sentence it comes from; False keeps it under its own key, `values` completed (who states a
    fact, which judge)."""
    main = values[_MAIN[key]]
    if court is not None and key in _COURT_ONLY and page not in court:
        if key == "decisione":
            voice = outline.voice_at(secs, page, 0)
            _to_party(out, voice.voice if voice else "parte", main, page)
        return True
    anchor = outline.anchor(values.get("passo") or main, pages, page)
    if key in ("decisione", "ratio", "standard"):
        who = _said_by(values.get("passo") or main, anchor, secs)
        passo = values.get("passo") or (anchor.sentence if anchor.share >= outline.ANCHORED else "")
        if who and who.kind == outline.MERITS_VOICE and not who.judged:
            _to_merits(out, who.who, _with_subject(main, who.who), passo, page)
            return True
        if who and who.kind == outline.PARTY_VOICE:
            _to_party(out, who.who, main, page)
            return True
    elif key == "giudici_di_merito":
        who = _said_by(values["passo"], anchor, secs)
        section = outline.voice_at(secs, anchor.page, anchor.offset) if secs else None
        if who and who.kind == outline.PARTY_VOICE:
            _to_party(out, who.who, main, page)
            return True
        if not (who and who.kind == outline.MERITS_VOICE) and not (
                section and section.voice.startswith(outline.MERITS_VOICE)):
            return True  # the Court's own words, or no one's: not a judge below
        values["giudice"] = values["giudice"] or (who.who if who else section.voice)
    elif key == "tesi_delle_parti" and outline.names_judge(values["parte"]):
        # Its sentence is the passage only when the judge below speaks in it, not the Court judging it.
        who = _said_by(main, anchor, secs) if anchor.share >= outline.ANCHORED else None
        if who and who.kind == outline.PARTY_VOICE:  # the party's criticism of the judge below
            _to_party(out, who.who, main, page)
            return True
        said = anchor.sentence if who and who.kind == outline.MERITS_VOICE else ""
        _to_merits(out, values["parte"], main, said, page)
        return True
    elif key == "questione" and _judges_a_judge(main):
        return True
    elif key == "fatti_accertati":
        who = _said_by(main, anchor)
        if who and who.kind == outline.PARTY_VOICE:
            _to_party(out, who.who, main, page)
            return True
        if _judges_a_judge(main):
            section = outline.voice_at(secs, anchor.page, anchor.offset) if secs else None
            if section is None or outline.is_court(section):
                return True  # the Court's verdict on the decision below: its reasons, not a fact
            if section.voice.startswith(outline.MERITS_VOICE):
                _to_merits(out, section.voice, main, "", page)
            else:
                _to_party(out, section.voice, main, page)
            return True
        if who and who.kind == outline.MERITS_VOICE and not _party_ground(secs, anchor):
            values["fonte"] = f"accertato {_by(who.who)}, come riferito dalla sentenza"
        else:
            values["fonte"] = _fonte(main, anchor, secs, pages, court)
    return False


def validate(data: dict[str, Any], chosen: list[tuple[int, str]],
             secs: list[outline.Section] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Only what the pages carry: an entry on a page that was not read goes; a passage of the ratio must be on
    its page (or the next), an amount and a dated year too. With the decision's map, what the Court decides
    comes from where the Court speaks: a "decisione" read on a party's ground is that party's thesis, a ratio or
    a standard read there goes.

    Then who speaks, read on the sentence each entry comes from (a page carries more than one voice): what the
    Court retells of the judges below goes to giudici_di_merito with its subject, what it retells of a party to
    tesi_delle_parti; a criticism of the decision below is a ground, not a fact or a question; a judge is not a
    party; every fact says who states it. Everything else is a reading, kept with its page."""
    pages = dict(chosen)
    court = outline.court_pages(secs, sorted(pages.items())) if secs else None
    out: dict[str, list[dict[str, Any]]] = {key: [] for key in _FIELDS}
    for key in _FIELDS:
        for item in data.get(key) or []:
            if not isinstance(item, dict) or not isinstance(item.get("pagina"), int):
                continue
            page = item["pagina"]
            near = _near(pages, page)
            if not near:
                continue
            values = _checked(key, item, near)
            if values is None or _diverted(out, key, values, page, pages, secs, court):
                continue
            out[key].append({**values, "pagina": page})
    return out


def _same_entry(entry: dict[str, Any]) -> str:
    """What makes two entries the same: everything they say, whatever page the part found it on."""
    return " ".join(str(v) for k, v in entry.items() if k != "pagina").lower()


def merge(parts: list[dict[str, list[dict[str, Any]]]]) -> dict[str, list[dict[str, Any]]]:
    """The matrices of the parts of one decision, as one: the first part's entries first, no entry twice."""
    out: dict[str, list[dict[str, Any]]] = {key: [] for key in _FIELDS}
    for part in parts:
        for key in _FIELDS:
            seen = {_same_entry(e) for e in out[key]}
            for entry in part.get(key, []):
                text = _same_entry(entry)
                if text not in seen:
                    seen.add(text)
                    out[key].append(entry)
    return out


def card(label: str, data: dict[str, list[dict[str, Any]]], pages: list[int]) -> dict[str, Any]:
    """The matrix as the lawyer sees it in the chat, before the writing starts."""
    return {"title": f"Matrice di {label}", "pages": pages,
            "sections": [{"title": title, "items": [_line(key, item) for item in data[key]]}
                         for key, title in _TITLES if data.get(key)]}


_TITLES = (("fatti_accertati", "Fatti accertati dalla sentenza"), ("questione", "Questione esaminata"),
           ("tesi_delle_parti", "Tesi delle parti (NON sono decisioni della Corte)"),
           ("giudici_di_merito", "Ragionamento dei giudici di merito, riferito dalla sentenza (NON è la decisione "
                                 "della Corte)"),
           ("decisione", "Che cosa decide"), ("ratio", "Ratio decidendi (perché)"), ("standard", "Standard applicato"),
           ("prove_usate", "Prove su cui si fonda"), ("cronologia", "Cronologia rilevante"),
           ("importi", "Importi (natura · soggetto · provvedimento)"), ("dispositivo", "Dispositivo (P.Q.M.)"),
           ("esiti", "Esiti delle questioni"))


def _line(key: str, item: dict[str, Any]) -> str:
    p = f"p. {item['pagina']}"
    if key == "ratio":
        return f"{item['perche']} ({p}): «{item['passo']}»"
    if key == "tesi_delle_parti":
        return f"{item['parte']}: {item['tesi']} ({p})"
    if key == "giudici_di_merito":
        said = f": «{item['passo']}»" if item.get("passo") else " [passo non individuato: da verificare]"
        return f"{item['giudice']}: {item['valutazione']} ({p}){said}"
    if key == "fatti_accertati" and item.get("fonte"):
        return f"{item['fatto']} ({item['fonte']}, {p})"
    if key == "cronologia":
        return f"{item['data']} – {item['evento']} ({p})"
    if key == "importi":
        shown = ", ".join(show_amount(a) for a in sorted(amounts_in(item["importo"] + " €"))) or item["importo"]
        return f"{shown} – {item['natura']} · {item['soggetto']} · {item['provvedimento']} ({p})"
    if key == "esiti":
        return f"{item['questione']} → {item['esito']} ({p})"
    return f"{next(iter(v for k, v in item.items() if k != 'pagina'))} ({p})"


# The note is cut at its end when it does not fit: what the Court decides and on which concrete facts comes first
# (run C's note lost its chronology, the Terni times of the ratio, and kept six facts about oil and extinguishers).
_NOTE_ORDER = ("decisione", "ratio", "giudici_di_merito", "cronologia", "standard", "importi", "dispositivo", "esiti",
               "questione", "prove_usate", "fatti_accertati", "tesi_delle_parti")


def note(label: str, matrix: dict[str, list[dict[str, Any]]], limit: int = NOTE_CHARS) -> str:
    """The matrix for the request. "" when nothing survived the check."""
    if not any(matrix.values()):
        return ""
    lines = [f"MATRICE DI {label} (estratta dalla sentenza prima di scrivere; ogni voce ha la sua pagina e i passi "
             f"tra virgolette sono verificati parola per parola). Usala così: ciò che la sentenza ACCERTA e DECIDE "
             f"si attribuisce alla Corte con la pagina; le TESI DELLE PARTI restano delle parti e il RAGIONAMENTO DEI "
             f"GIUDICI DI MERITO resta loro (la Corte lo riferisce, spesso per criticarlo); ciò che sostieni tu "
             f"sul nostro caso è una tua tesi e va scritta come tale; ogni importo con la sua natura."]
    titles = dict(_TITLES)
    for key in _NOTE_ORDER:
        if matrix.get(key):
            lines.append(f"- {titles[key]}: " + "; ".join(_line(key, item) for item in matrix[key]))
    text = "\n".join(lines)
    return clip(text, limit, "; ")


def status_line(*matrices: dict[str, list[dict[str, Any]]]) -> str:
    """What the matrices hold, and how much of it was checked on the text: the passages copied word for word and
    the figures are; the rest is the model's reading, with its page ("46 voci verificate" said otherwise)."""
    total = sum(len(v) for m in matrices for v in m.values())
    passages = sum(len(m.get("ratio", [])) + sum(1 for g in m.get("giudici_di_merito", []) if g.get("passo"))
                   for m in matrices)
    figures = sum(len(m.get("importi", [])) for m in matrices)
    return (f"{total} voci, ciascuna con la sua pagina; verificati sul testo {passages} passi copiati parola per "
            f"parola e {figures} importi; il resto è una lettura del modello")


def natures(matrix: dict[str, list[dict[str, Any]]]) -> dict[int, list[tuple[str, int]]]:
    """{amount in cents: [(nature, page)]} - what each figure of the decision is."""
    out: dict[int, list[tuple[str, int]]] = {}
    for item in matrix.get("importi", []):
        for amount in amounts_in(item["importo"] + " €"):
            out.setdefault(amount, []).append((item["natura"], item["pagina"]))
    return out
