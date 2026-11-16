"""Two structured views of a case, rendered by the app as cards (`ui` events).

- NORME: every article the answer or the written document relies on, verified in the library, with what it says,
  how it applies to the facts, why it and not the neighbouring norms, and where it came from (the request, the
  attachments, the playbook of the atto, a search). The model explains; it never chooses which articles exist:
  the list is extracted from the text and each one is looked up. With NORMS_CARD_LINES the code also says what each
  article says (its own opening) and the model writes the one line that applies it, and the verdict.
- ANALISI DEL CASO: the links between the facts of the case file and the norms, by degree (1 evident, 2 seen on
  a closer reading, 3 a chain no single document states), then attack and defence for both sides, each built on
  those links. Every element of a link is a literal quote of a page of the case file, or a verified article: a
  quote that is not on the page, an article that does not exist or a figure nobody gave drops it. A link that
  cannot be shown is not a link.

Both run as one schema-constrained generation (llama-server's JSON grammar), so the output always parses. With
SHORT_ANALYSIS the analysis the model writes leaves out what the code finds (the link numbers, the document and page
of each quote, what each article says): `expand_analysis` puts it back before the checks.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .amounts import amounts_in, derivable, near_any
from .dates import dates_in, has_date
from .legal import router
from .legal.library import Article, Library
from .legal.terms import date_intervals, fix_day_counts, kept_term_contradiction
from .moneywords import inconsistent_money_words
from .textmatch import quote_found, sentences

STRUCTURED_SAMPLING = {"temperature": 0.3, "top_p": 0.8, "top_k": 20, "min_p": 0.0}

MAX_NORMS = 6
MAX_ALTERNATIVES = 5
NORMS_MAX_TOKENS = 2600
# rfc/046 C1: the card the model writes a line of. The limits are the grammar's worst case at 2.5 characters a token
# (digits go one by one) plus its keys, so that a line at its longest still ends the JSON; nothing waits for them.
NORMS_LINE_CHARS = 240  # of the line that applies a norm to the facts
NORMS_REASON_CHARS = 160  # of the reason a neighbouring norm does not apply
NORMS_LINE_DISCARDED = 3  # neighbours the model may give a reason for
_NORMS_BASE_TOKENS, _NORMS_LINE_TOKENS, _NORMS_REASON_TOKENS = 60, 140, 90
_LINE = {"type": "string", "minLength": 20, "maxLength": NORMS_LINE_CHARS}  # how a norm applies, as a line
LEAD_CHARS = 320  # of the official text, what the card says the article says
ANALYSIS_MAX_TOKENS = 4000
ANALYSIS_SHORT_MAX_TOKENS = 3200  # rfc/046 C2: the same room above a typical analysis, which is about a fifth shorter
ARTICLE_CHARS = 1100  # of the official text, in the prompt
CARD_TEXT_CHARS = 2400  # of the official text, in the card
MATERIAL_CHARS = 18_000  # the case file the analysis reads, whole when it fits
DIGEST_CHARS = 1800
# What each part of the request the model reads is cut to, so that a long answer or case file leaves room for the norms.
_PROMPT_CHARS = 2500
_CASE_CHARS = 3500
_WRITTEN_CHARS = 2500  # the answer already given, or the text already written in the document
_NEIGHBOUR_CHARS = 350  # of a nearby norm the model may swap in
_ANALYSIS_PROMPT_CHARS = 4000
_DIGEST_REASONING_CHARS = 220
_DIGEST_MOVE_CHARS = 160
DIGEST_HEAD = "[Norme spiegate:"

# "Trova i collegamenti", "strategie di attacco e difesa", "analizza il fascicolo", "punti deboli".
_WANTS_ANALYSIS = re.compile(
    r"collegament|connession|\bness[oi]\b|correlazion|"
    r"strategi\w*\s+(?:\w+\s+){0,3}(?:attacc|difes|difensiv|offensiv)|(?:attacc|difes)\w*\s+e\s+(?:attacc|difes)|"
    r"\b(?:attacco|difesa)\b.{0,60}\bcontroparte|mosse\s+(?:della\s+)?controparte|"
    r"punti\s+(?:di\s+forza|deboli|di\s+debolezza)|"
    r"analizz\w*\s+(?:il\s+|l'|la\s+)?(?:caso|fascicolo|pratica|vicenda|allegat\w*\s+e\s+trova)|"
    r"analisi\s+(?:del\s+caso|del\s+fascicolo|della\s+pratica|strategica)",
    re.IGNORECASE)


def wants_analysis(prompt: str) -> bool:
    return bool(_WANTS_ANALYSIS.search(prompt))


# -- the norms ------------------------------------------------------------------------------------------------

@dataclass
class Norm:
    article: Article
    origin: str


# Where a norm of a card comes from when nothing attached it: the model chose it, the library verified it.
DEFAULT_ORIGIN = "scelta dall'agente e verificata sul testo ufficiale"


def origins(library: Library, prompt: str, passages: str, anchors: Iterable[tuple[str, str]],
             sources: str) -> dict[tuple[str, str], str]:
    """How each candidate article reached the answer, first reason wins."""
    out: dict[tuple[str, str], str] = {}

    def mark(keys: Iterable[tuple[str, str]], why: str) -> None:
        for key in keys:
            out.setdefault(key, why)

    mark(((c.act, c.num) for c in library.citations(prompt)), "citata nella richiesta")
    mark(((c.act, c.num) for c in library.citations(passages)), "citata negli allegati")
    mark(anchors, "norma di riferimento per questo tipo di atto")
    mark(router.topic_anchors(prompt), "norma di riferimento per la materia della richiesta")
    mark(router.topic_anchors(passages), "individuata dai fatti degli allegati")
    mark(((c.act, c.num) for c in library.citations(sources)), "trovata cercando nel codice le parole della richiesta")
    return out


def cited_norms(library: Library | None, text: str, origins: dict[tuple[str, str], str],
                explained: set[str] | frozenset[str] = frozenset(), as_of: str | None = None) -> list[Norm]:
    """The articles the text cites that the library holds, in order, at most MAX_NORMS, without the ones the
    conversation already explained."""
    if library is None or not library.available or not text:
        return []
    norms: list[Norm] = []
    seen: set[tuple[str, str]] = set()
    for citation in library.citations(text):
        article = library.article(citation.act, citation.num, as_of)
        if article is None or (article.act, article.num) in seen or article.citation in explained:
            continue
        seen.add((article.act, article.num))
        norms.append(Norm(article, origins.get((article.act, article.num), DEFAULT_ORIGIN)))
        if len(norms) == MAX_NORMS:
            break
    return norms


def alternatives(library: Library, sources: str, cited: list[Norm], as_of: str | None = None) -> list[Article]:
    """Neighbouring norms the answer did not use: the other verified sources of the request. Not a fresh search:
    the words of a question find the procedura penale as readily as the norm next door."""
    taken = {(n.article.act, n.article.num) for n in cited}
    acts = {n.article.act for n in cited}  # the same code: a norm of the c.p.p. is no alternative to the c.c.
    out: list[Article] = []
    for article in (library.article(c.act, c.num, as_of) for c in library.citations(sources)):
        if article is not None and article.act in acts and (article.act, article.num) not in taken:
            taken.add((article.act, article.num))
            out.append(article)
    return out[:MAX_ALTERNATIVES]


def explained_in(history: list[dict[str, Any]]) -> set[str]:
    """The articles an earlier norms card of this conversation already explained (its digest is in the history)."""
    out: set[str] = set()
    for message in history:
        content = message.get("content") or ""
        for line in content.splitlines():
            if line.startswith(DIGEST_HEAD):
                out |= {part.strip() for part in line[len(DIGEST_HEAD):].rstrip("]").split(";") if part.strip()}
    return out


def _clip(text: str, limit: int) -> str:
    return router.clip(text.strip(), limit)


_NORMS_ROLE = """Sei un avvocato italiano esperto. Spieghi a un collega le norme usate in una risposta o in un atto \
sul caso concreto, in italiano, con linguaggio tecnico ma chiaro e frasi brevi.
"""
_NORMS_SUMMARY = """- sintesi: cosa dispone l'articolo, in 1-2 frasi, fedele al TESTO UFFICIALE fornito (non a ciò che ricordi);
"""
_NORMS_LINK = """- collegamento: come si applica ai fatti di questo caso: quale fatto (con data, importo o documento) soddisfa \
quale requisito della norma, oppure quale requisito manca; per i termini usa i GIORNI TRA LE DATE forniti e \
non ripetere un calcolo della risposta senza controllarlo;
"""
_NORMS_WHY = """- perche: perché questa norma e non un'altra: cosa la rende quella giusta per questi fatti; se tra le NORME \
VICINE ce n'è una che sembrerebbe applicabile, di' perché non lo è;
"""
# An unfit norm is said so where the card has room for it: in "perche", or in the one line that applies the norm.
_NORMS_FIT = """- pertinenza: "piena" se i fatti rientrano nella fattispecie; "dubbia" se manca un requisito o un fatto per \
deciderlo; "non pertinente" se la norma regola un'altra fattispecie (es. una norma sull'appalto citata per una \
vendita o fornitura): in quel caso dillo in "{where}" e indica quale delle NORME VICINE va usata. Non giustificare \
mai una norma che non si applica.
"""
_NORMS_REJECTED = """In "scartate" metti solo le NORME VICINE che un collega potrebbe davvero considerare per questi fatti, con la \
ragione concreta per cui non si applicano o non bastano (una frase); ometti quelle estranee. Le NORME DA \
SPIEGARE possono essere complementari tra loro (una dà il diritto, un'altra il termine): non presentarle come \
alternative. Non citare altre \
norme, sentenze o fatti che non sono nel materiale fornito."""

NORMS_SYSTEM = (_NORMS_ROLE + "Per ogni norma dell'elenco:\n" + _NORMS_SUMMARY + _NORMS_LINK + _NORMS_WHY
                + _NORMS_FIT.format(where="perche") + _NORMS_REJECTED)
# rfc/046 C1: the card already holds the official text; the model writes the line that applies it, and the verdict.
NORMS_LINES_SYSTEM = (_NORMS_ROLE + "Per ogni norma dell'elenco il testo ufficiale è già sulla scheda: non riassumerlo "
                      "e non spiegare perché l'hai scelta. Il collegamento è una riga sola, al massimo "
                      f"{NORMS_LINE_CHARS} caratteri. Scrivi:\n"
                      + _NORMS_LINK + _NORMS_FIT.format(where="collegamento") + _NORMS_REJECTED)


_FIT = {"type": "string", "enum": ["piena", "dubbia", "non pertinente"]}
_FITS = {"piena": "full", "dubbia": "doubtful", "non pertinente": "unfit"}


def norms_schema(norms: list[Norm], others: list[Article], lines: bool = False) -> dict[str, Any]:
    """What the model writes of the norms: the explanation of each, or with `lines` (rfc/046 C1) the one line that
    applies it to the facts and its verdict, and a short reason for a few of the neighbours."""
    text = {"type": "string", "minLength": 20, "maxLength": 600}
    fields = ({"collegamento": _LINE, "pertinenza": _FIT} if lines else
              {"sintesi": text, "collegamento": text, "perche": text, "pertinenza": _FIT})
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "norme": {"type": "array", "minItems": len(norms), "maxItems": len(norms), "items": {
                "type": "object",
                "properties": {"norma": {"type": "string", "enum": [n.article.citation for n in norms]}, **fields},
                "required": ["norma", *fields]}},
        },
        "required": ["norme"],
    }
    if others:
        reason = {"type": "string", "minLength": 10, "maxLength": NORMS_REASON_CHARS if lines else 300}
        schema["properties"]["scartate"] = {
            "type": "array", "maxItems": min(len(others), NORMS_LINE_DISCARDED) if lines else len(others), "items": {
                "type": "object",
                "properties": {"norma": {"type": "string", "enum": [a.citation for a in others]}, "motivo": reason},
                "required": ["norma", "motivo"]}}
        schema["required"].append("scartate")
    return schema


def norms_max_tokens(norms: list[Norm], others: list[Article], lines: bool = False) -> int:
    """The output limit of the norms card: with `lines`, what its schema can write at the most."""
    if not lines:
        return NORMS_MAX_TOKENS
    return min(NORMS_MAX_TOKENS, _NORMS_BASE_TOKENS + _NORMS_LINE_TOKENS * len(norms)
               + _NORMS_REASON_TOKENS * min(len(others), NORMS_LINE_DISCARDED))


def lead(article: Article, chars: int = LEAD_CHARS) -> str:
    """What an article says, in its own words: the first sentences of the official text that fit `chars`."""
    out = ""
    for sentence in sentences(article.text):
        if len(out) + len(sentence) + 1 > chars:
            break
        out = f"{out} {sentence}".strip()
    return out or _clip(article.text, chars)


def _article_block(article: Article, chars: int = ARTICLE_CHARS) -> str:
    return f"{router.article_head(article)}\n{_clip(article.text, chars)}"


def norms_messages(prompt: str, reply: str, written: str, case_text: str, norms: list[Norm],
                   others: list[Article], lines: bool = False) -> list[dict[str, str]]:
    parts = [f"RICHIESTA DELL'AVVOCATO:\n{_clip(prompt, _PROMPT_CHARS)}"]
    if case_text:
        parts.append(f"FATTI DAGLI ALLEGATI (estratti):\n{_clip(case_text, _CASE_CHARS)}")
    if reply.strip():
        parts.append(f"RISPOSTA DATA:\n{_clip(reply, _WRITTEN_CHARS)}")
    if written.strip():
        parts.append(f"TESTO SCRITTO NEL DOCUMENTO:\n{_clip(written, _WRITTEN_CHARS)}")
    parts.append("NORME DA SPIEGARE (copie ufficiali; applicabilità e transitori da verificare):\n" + "\n\n".join(_article_block(n.article)
                                                                                for n in norms))
    if others:
        parts.append("NORME VICINE NON USATE:\n" + "\n\n".join(_article_block(a, _NEIGHBOUR_CHARS) for a in others))
    if days := date_intervals(f"{case_text}\n{written}", f"{prompt}\n{reply}"):
        parts.append(days)
    system = NORMS_LINES_SYSTEM if lines else NORMS_SYSTEM
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def norms_errors(data: dict[str, Any]) -> str | None:
    """The correction to ask for once, when an explanation says a term was kept that the days contradict."""
    errors = [f"{item.get('norma')}: {error}" for item in data.get("norme") or []
              if (error := kept_term_contradiction(f"{item.get('collegamento', '')}\n{item.get('perche', '')}"))]
    if not errors:
        return None
    return ("Correggi il JSON: nei punti seguenti il calcolo del termine è sbagliato. " + "; ".join(errors)
            + ". Riscrivi tutte le voci con la conclusione giusta, anche se la RISPOSTA DATA diceva il contrario "
              "(in quel caso dillo nel collegamento).")


def _counted(raw: dict[str, Any], key: str) -> str:
    """What the model wrote under `key`, with the day counts made right."""
    return fix_day_counts(str(raw.get(key, "")).strip())[0]


def _norm_row(article: Article, origin: str, raw: dict[str, Any]) -> dict[str, Any]:
    """A norm of a card: the article as the library holds it, and what the model says of it with the day counts
    made right - or, when they cannot be, a warning on the row."""
    row = {"ref": article.citation, "rubrica": article.rubrica, "act": article.title, "origin": origin,
           "summary": str(raw.get("sintesi", "")).strip(),
           "link": _counted(raw, "collegamento"), "why": _counted(raw, "perche"),
           "fit": _FITS.get(raw.get("pertinenza"), "unrated"),
           "text": _clip(article.text, CARD_TEXT_CHARS), "vigenza": article.vigenza, "url": article.url}
    if error := kept_term_contradiction(f"{row['link']}\n{row['why']}"):
        row["warning"] = f"Calcolo del termine da verificare: {error}."
    return row


def _from_library(article: Article, raw: dict[str, Any]) -> dict[str, Any]:
    """An explanation with what the article says put in by code: its own opening, never a model's summary."""
    return {**raw, "sintesi": lead(article)}


def norms_props(norms: list[Norm], others: list[Article], data: dict[str, Any],
                lines: bool = False) -> dict[str, Any] | None:
    by_ref = {n.article.citation: n for n in norms}
    rows: list[dict[str, Any]] = []
    for item in data.get("norme") or []:
        norm = by_ref.pop(str(item.get("norma")), None)
        if norm is None:
            continue
        rows.append(_norm_row(norm.article, norm.origin, _from_library(norm.article, item) if lines else item))
    if not rows:
        return None
    other = {a.citation: a for a in others}
    discarded = []
    for item in data.get("scartate") or []:
        a = other.pop(str(item.get("norma")), None)
        if a is not None and str(item.get("motivo", "")).strip():
            discarded.append({"ref": a.citation, "rubrica": a.rubrica, "reason": str(item["motivo"]).strip(),
                              "url": a.url})
    digest = DIGEST_HEAD + " " + "; ".join(r["ref"] for r in rows) + "]\n" + "\n".join(
        f"- {r['ref']}{' (NON PERTINENTE)' if r['fit'] == 'unfit' else ''}: {r['link']}" for r in rows)
    return {"title": "Norme utilizzate", "norms": rows, "discarded": discarded, "digest": _clip(digest, DIGEST_CHARS)}


# -- the analysis ---------------------------------------------------------------------------------------------

_ANALYSIS_ROLE = """Sei un avvocato italiano esperto di contenzioso. Analizzi il materiale di un caso per trovare \
i COLLEGAMENTI tra i fatti e tra i fatti e le norme, e su quelli costruisci le strategie. Scrivi in italiano.

Regola assoluta: un collegamento esiste solo se lo puoi mostrare. """
_ANALYSIS_ELEMENTS = """Ogni elemento di un collegamento è:
- un "fatto": la CITAZIONE LETTERALE (copiata parola per parola, 5-30 parole) di un passo del MATERIALE, con il \
numero del documento e della pagina indicati nell'intestazione del passo ([doc. N · nome · p. P]); doc 0 è la \
richiesta dell'avvocato;
- oppure una "norma": un articolo delle FONTI VERIFICATE scritto come "art. N codice".
"""
# rfc/046 C2: the code numbers the links, finds each quote in the case file, names the norms of a link and puts in
# what each article says; the model writes the quotes, the reasoning, the strategies and a line on each norm.
_ANALYSIS_SHORT_ELEMENTS = """Ogni collegamento ha almeno due elementi, di due tipi:
- "fatti": la CITAZIONE LETTERALE (copiata parola per parola, 5-30 parole) di un passo del MATERIALE; non scrivere \
il numero del documento né della pagina: li trova il sistema. Doc 0 è la richiesta dell'avvocato;
- "norme": un articolo delle FONTI VERIFICATE scritto come "art. N codice".
I collegamenti sono numerati C1, C2, ... nell'ordine in cui li scrivi: le strategie li citano così.
"""
_ANALYSIS_RULES = """Niente fatti presunti, niente date o importi che non sono nel materiale, niente sentenze. Se di un grado non \
trovi collegamenti reali, non metterne: una lista corta e vera vale più di una lunga e congetturale.

Date e termini: usa i GIORNI TRA LE DATE forniti, non contare tu; un termine di N giorni è rispettato solo se i \
giorni trascorsi sono al massimo N.

Gradi:
- grado 1: evidente, salta all'occhio: un fatto che soddisfa direttamente un requisito di una norma, o due \
documenti che dicono la stessa cosa (o il contrario) in modo esplicito.
- grado 2: percettibile con una lettura attenta: richiede un passaggio di ragionamento, come confrontare date, \
importi, nomi o firme tra documenti diversi, o calcolare un termine.
- grado 3: non immediatamente collegabile da una persona: una catena di almeno 3 elementi di documenti diversi \
in cui nessun documento da solo dice la conclusione, ma insieme la dimostrano.
Esempio di grado 3 (solo come forma): una clausola del contratto fissa un termine + un documento di consegna \
ne fa decorrere il dies a quo + una lettera successiva arriva dopo la scadenza + la norma che prevede la \
decadenza: nessuno dei tre documenti parla degli altri, ma insieme rendono infondata la pretesa avversaria.
Quando un collegamento si regge su una norma, metti la norma tra i suoi elementi.
Per ogni collegamento indica se è favorevole o sfavorevole al nostro assistito.

Strategie: per il nostro ASSISTITO e per la CONTROPARTE, ciascuno in ATTACCO (cosa può chiedere o eccepire) e in \
DIFESA (come si protegge dagli argomenti dell'altro). Ogni strategia si regge su uno o più collegamenti (per id) \
e una "contromossa": per le strategie del nostro assistito, la replica prevedibile della controparte; per \
quelle della controparte, la nostra risposta. Copri tutte e quattro le combinazioni \
(assistito-attacco, assistito-difesa, controparte-attacco, controparte-difesa) quando i collegamenti lo \
consentono. Strategie leali (art. 88 c.p.c.): mai negare un fatto vero, si contesta la prova o la rilevanza."""
_ANALYSIS_NORMS = """Norme: per ogni articolo che usi nei collegamenti, una sintesi di cosa dispone (fedele al testo fornito), come \
si collega al caso (a parole, non con gli id), perché è quella giusta e se è pienamente pertinente."""
_ANALYSIS_SHORT_NORMS = f"""Norme: per ogni articolo che usi nei collegamenti, come si collega al caso in una riga \
(a parole, non con gli id; al massimo {NORMS_LINE_CHARS} caratteri) e se è pienamente pertinente: il testo \
dell'articolo lo aggiunge il sistema."""

ANALYSIS_SYSTEM = _ANALYSIS_ROLE + _ANALYSIS_ELEMENTS + _ANALYSIS_RULES + "\n\n" + _ANALYSIS_NORMS
ANALYSIS_SHORT_SYSTEM = _ANALYSIS_ROLE + _ANALYSIS_SHORT_ELEMENTS + _ANALYSIS_RULES + "\n\n" + _ANALYSIS_SHORT_NORMS


_FACT_OR_NORM = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "enum": ["fatto", "norma"]},
        "doc": {"type": "integer", "minimum": 0, "maximum": 999},
        "pagina": {"type": "integer", "minimum": 0, "maximum": 9999},
        "testo": {"type": "string", "minLength": 5, "maxLength": 260},
    },
    "required": ["tipo", "doc", "pagina", "testo"],
}


def analysis_schema(compact: bool = False) -> dict[str, Any]:
    """What the model writes of a case. `compact` (rfc/046 C2): only what takes judgment - the quotes and norms of
    a link without ids, types, documents or pages, and a line and a verdict on each norm; `expand_analysis` puts
    the rest back, so that the checks read the same shape either way."""
    short = {"type": "string", "minLength": 3, "maxLength": 140}
    text = {"type": "string", "minLength": 10, "maxLength": 600}
    effect = {"type": "string", "enum": ["favorevole", "sfavorevole", "neutro"]}
    if compact:
        quote = _FACT_OR_NORM["properties"]["testo"]
        link: dict[str, Any] = {
            "grado": {"type": "integer", "enum": [1, 2, 3]},
            "titolo": short,
            "fatti": {"type": "array", "minItems": 1, "maxItems": 4, "items": quote},  # 4 and 2: the 6 elements of a link
            "norme": {"type": "array", "maxItems": 2, "items": {"type": "string", "minLength": 5, "maxLength": 80}},
            "ragionamento": text,
            "effetto": effect,
        }
        norm = {"norma": short, "collegamento": _LINE, "pertinenza": _FIT}
    else:
        link = {
            "id": {"type": "string", "pattern": "^C[0-9]{1,2}$"},
            "grado": {"type": "integer", "enum": [1, 2, 3]},
            "titolo": short,
            "elementi": {"type": "array", "minItems": 2, "maxItems": 6, "items": _FACT_OR_NORM},
            "ragionamento": text,
            "effetto": effect,
        }
        norm = {"norma": short, "sintesi": text, "collegamento": text, "perche": text, "pertinenza": _FIT}
    return {
        "type": "object",
        "properties": {
            "parti": {"type": "object", "properties": {"assistito": short, "controparte": short},
                      "required": ["assistito", "controparte"]},
            "collegamenti": {"type": "array", "maxItems": 12, "items": {
                "type": "object", "properties": link, "required": list(link)}},
            "strategie": {"type": "array", "maxItems": 10, "items": {
                "type": "object",
                "properties": {
                    "parte": {"type": "string", "enum": ["assistito", "controparte"]},
                    "tipo": {"type": "string", "enum": ["attacco", "difesa"]},
                    "titolo": short,
                    "mossa": text,
                    "collegamenti": {"type": "array", "minItems": 1, "maxItems": 5,
                                     "items": {"type": "string", "pattern": "^C[0-9]{1,2}$"}},
                    "contromossa": {"type": "string", "maxLength": 500},
                },
                "required": ["parte", "tipo", "titolo", "mossa", "collegamenti", "contromossa"]}},
            "norme": {"type": "array", "maxItems": MAX_NORMS, "items": {
                "type": "object", "properties": norm, "required": list(norm)}},
        },
        "required": ["parti", "collegamenti", "strategie", "norme"],
    }


Page = tuple[int, str, int, str]  # (document number, name, page, text); document 0 is the request


def material(pages: list[Page], passages: str, limit: int = MATERIAL_CHARS) -> list[Page]:
    """The pages the analysis reads: all of them when they fit; otherwise the passages chosen for the request
    first, then the other pages in order (the opening of each document before the rest)."""
    if sum(len(p[3]) for p in pages) <= limit:
        return pages
    wanted = {(name, int(page)) for name, page in re.findall(r"^\[(.+?), p\. (\d+)\](?: ·[^\n]*)?$", passages, re.MULTILINE)}
    order = [p for p in pages if (p[1], p[2]) in wanted]
    order += sorted((p for p in pages if (p[1], p[2]) not in wanted), key=lambda p: (p[2] > 1, p[0], p[2]))
    chosen: list[Page] = []
    used = 0
    for p in order:
        if used + len(p[3]) > limit:
            room = limit - used
            if room > 600:
                chosen.append((p[0], p[1], p[2], _clip(p[3], room)))
                used = limit
            continue
        chosen.append(p)
        used += len(p[3])
    return sorted(chosen, key=lambda p: (p[0], p[2]))


def case_sources(library: Library | None, prompt: str, pages: list[Page]) -> str:
    """The verified norms for an analysis: the ones the request and the attachments cite, then the ones of the
    subjects their facts are about. No lexical search: "trova i collegamenti di primo grado" matches nothing of
    the law the case turns on."""
    material_text = "\n".join(p[3] for p in pages)
    cited = [(c.act, c.num) for c in library.citations(prompt)] if library is not None and library.available else []
    return router.sources_for(library, "", material_text,
                              [*cited, *router.topic_anchors(prompt), *router.topic_anchors(material_text)],
                              conversation=prompt)


def analysis_messages(prompt: str, pages: list[Page], sources: str, total_docs: int,
                      precedents: dict[int, str] | None = None, compact: bool = False) -> list[dict[str, str]]:
    precedents = precedents or {}
    body = "\n\n".join(f"[doc. {n} · {name} · p. {page}"
                       + (f" · PRECEDENTE {precedents[n]} di un altro processo" if n in precedents else "")
                       + f"]\n{text}" for n, name, page, text in pages)
    parts = [f"RICHIESTA DELL'AVVOCATO (doc. 0, p. 0):\n{_clip(prompt, _ANALYSIS_PROMPT_CHARS)}"]
    if body:
        shown = len({p[0] for p in pages})
        parts.append(f"MATERIALE DEL FASCICOLO ({shown} di {total_docs} documenti; selezione di passaggi, "
                     f"non certificazione di lettura integrale). Limita le conclusioni al materiale visibile:\n{body}")
    if precedents:
        parts.append("ATTENZIONE: i documenti segnati PRECEDENTE sono sentenze di un ALTRO processo, invocate come "
                     "giurisprudenza. Le loro parti NON sono le parti del nostro caso: l'assistito e la controparte "
                     "si ricavano dalla RICHIESTA (chi assiste l'avvocato e contro chi). I fatti accertati nel "
                     "precedente servono a confrontarli con i nostri (distinguishing), non sono fatti del nostro caso.")
    if sources:
        parts.append(f"FONTI VERIFICATE:\n{sources}")
    if days := date_intervals(body, prompt):
        parts.append(days)
    system = ANALYSIS_SHORT_SYSTEM if compact else ANALYSIS_SYSTEM
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def _article_in(library: Library | None, text: str) -> Article | None:
    """The first article the text cites that the library holds."""
    if library is None:
        return None
    return next((a for c in library.citations(text) if (a := library.article(c.act, c.num)) is not None), None)


def expand_analysis(data: dict[str, Any], pages: list[Page], prompt: str, library: Library | None) -> dict[str, Any]:
    """The compact analysis the model wrote, in the shape `validate_analysis` reads (`analysis_schema()`): the links
    numbered in their order, each quote with the document and page where the case file has it (none where it does
    not: the check drops it), each norm of a link as an element, and what each norm says from the library. Nothing
    is decided here: every quote and article is checked afterwards as it is today."""
    # The case file first: a passage the request repeats is evidence in the document, not in the lawyer's words.
    places = [*pages, (0, "richiesta", 0, prompt)]

    def fact(quote: Any) -> dict[str, Any]:
        doc, page = next(((n, pg) for n, _, pg, text in places if quote_found(str(quote), text)), (0, 0))
        return {"tipo": "fatto", "doc": doc, "pagina": page, "testo": quote}

    links = [{"id": f"C{number}", **{k: v for k, v in raw.items() if k not in ("fatti", "norme")},
              "elementi": [*map(fact, raw.get("fatti") or []),
                           *({"tipo": "norma", "doc": 0, "pagina": 0, "testo": n} for n in raw.get("norme") or [])]}
             for number, raw in enumerate(data.get("collegamenti") or [], 1)]
    norms = []
    for raw in data.get("norme") or []:
        article = _article_in(library, str(raw.get("norma", "")))
        norms.append(raw if article is None else _from_library(article, raw))
    return {**data, "collegamenti": links, "norme": norms}


def _figures_given(text: str, known: str, allowed: set[int]) -> bool:
    """Numeric checks for every narrative field. A nearby date is not proof of a computed deadline."""
    return (all(has_date(known, d) for d in dates_in(text))
            and all(near_any(a, allowed) for a in amounts_in(text))
            and not inconsistent_money_words(text) and not kept_term_contradiction(text))


def validate_analysis(data: dict[str, Any], pages: list[Page], prompt: str, library: Library | None,
                      origins_of: dict[tuple[str, str], str] | None = None) -> dict[str, Any]:
    """Keeps what can be shown: each element found where it says (or moved to the page it is on), each norm in
    the library; a link with fewer than two such elements, or none from the facts, goes; so does a strategy left
    without links."""
    docs = [(0, "richiesta", 0, prompt), *pages]
    known = "\n".join(p[3] for p in docs)
    allowed = derivable(amounts_in(known))
    dropped: list[str] = []
    links: list[dict[str, Any]] = []
    norms_used: dict[str, Article] = {}

    def element(item: dict[str, Any]) -> dict[str, Any] | None:
        quote = str(item.get("testo", "")).strip()
        if item.get("tipo") == "norma":
            if (article := _article_in(library, quote)) is None:
                return None
            norms_used.setdefault(article.citation, article)
            return {"kind": "norm", "ref": article.citation, "rubrica": article.rubrica, "url": article.url}
        doc, page = item.get("doc"), item.get("pagina")
        here = [p for p in docs if p[0] == doc and p[2] == page]
        elsewhere = [p for p in docs if p[0] == doc and p[2] != page] + [p for p in docs if p[0] != doc]
        for n, name, pg, text in here + elsewhere:
            if quote_found(quote, text):
                return {"kind": "fact", "doc": n, "name": name, "page": pg, "quote": quote.strip(' "«»')}
        return None

    for number, raw in enumerate(data.get("collegamenti") or [], 1):
        title = str(raw.get("titolo", "")).strip()
        elements = [e for e in (element(i) for i in raw.get("elementi") or []) if e is not None]
        unique = list({(e.get("doc"), e.get("page"), e.get("quote"), e.get("ref")): e for e in elements}.values())
        reasoning = _counted(raw, "ragionamento")
        if len(unique) < 2 or not any(e["kind"] == "fact" for e in unique):
            dropped.append(f"Collegamento {number}: elementi non trovati negli atti")
            continue
        if not all(_figures_given(value, known, allowed) for value in (title, reasoning)):
            dropped.append(f"Collegamento {number}: date, importi o calcoli senza riscontro")
            continue
        degree = int(raw.get("grado") or 1)
        if degree == 3 and len(unique) < 3:
            degree = 2  # a chain of two is a link seen on a closer reading, not a hidden one
        links.append({"id": str(raw.get("id") or f"C{len(links) + 1}"), "degree": degree, "title": title,
                      "elements": unique, "reasoning": reasoning, "effect": raw.get("effetto") or "neutro"})
    # Ids as the model gave them, unique.
    seen_ids: set[str] = set()
    for i, link in enumerate(links, 1):
        if link["id"] in seen_ids:
            link["id"] = f"C{i}"
        seen_ids.add(link["id"])
    valid = {link["id"] for link in links}
    strategies = []
    for raw in data.get("strategie") or []:
        refs = [r for r in raw.get("collegamenti") or [] if r in valid]
        title, move, counter = (str(raw.get("titolo", "")).strip(), _counted(raw, "mossa"), _counted(raw, "contromossa"))
        if not refs or not all(_figures_given(value, known, allowed) for value in (title, move, counter)):
            dropped.append("Strategia: collegamenti, date, importi o calcoli senza riscontro")
            continue
        strategies.append({"party": raw.get("parte"), "kind": raw.get("tipo"),
                           "title": title, "move": move, "links": refs, "counter": counter})
    norms = []
    for raw in data.get("norme") or []:
        article = _article_in(library, str(raw.get("norma", "")))
        if article is None or any(n["ref"] == article.citation for n in norms):
            continue
        row = _norm_row(article, (origins_of or {}).get((article.act, article.num), DEFAULT_ORIGIN), raw)
        # A norm's summary may cite its legal figures; case applications may only use the case's figures.
        if (not _figures_given(row["summary"], article.text, derivable(amounts_in(article.text)))
                or not all(_figures_given(row[key], known, allowed) for key in ("link", "why"))):
            dropped.append("Norma: date, importi o calcoli della spiegazione senza riscontro")
            continue
        norms.append(row)
    parties = data.get("parti") or {}
    checked_parties = {}
    for key, field in (("client", "assistito"), ("opponent", "controparte")):
        value = str(parties.get(field, "")).strip()
        checked_parties[key] = value if _figures_given(value, known, allowed) else ""
    props = {"title": "Analisi del caso", "parties": checked_parties,
             "links": sorted(links, key=lambda link: link["degree"]), "strategies": strategies, "norms": norms,
             "dropped": dropped, "documents": len({p[0] for p in pages})}
    props["digest"] = analysis_digest(props)
    return props


def analysis_digest(props: dict[str, Any]) -> str:
    lines = ["[Analisi del caso]"]
    for link in props["links"]:
        where = "; ".join(f"doc. {e['doc']} p. {e['page']}" if e["kind"] == "fact" else e["ref"]
                          for e in link["elements"])
        lines.append(f"{link['id']} ({link['degree']}° grado, {link['effect']}): {link['title']} - "
                     f"{_clip(link['reasoning'], _DIGEST_REASONING_CHARS)} [{where}]")
    for i, s in enumerate(props["strategies"], 1):
        lines.append(f"S{i} {s['party']}/{s['kind']}: {s['title']} - {_clip(s['move'], _DIGEST_MOVE_CHARS)} "
                     f"({', '.join(s['links'])})")
    return _clip("\n".join(lines), DIGEST_CHARS)


def analysis_facts(props: dict[str, Any], missing: int = 0) -> str:
    """What an analysis run found, as facts for the voice that writes its reply before the card (rfc/039)."""
    links = props["links"]
    count = {d: sum(1 for link in links if link["degree"] == d) for d in (1, 2, 3)}
    parties = props["parties"]
    facts = [f"collegamenti verificati sugli allegati o sulle norme: {len(links)}"
             + (f" (primo grado {count[1]}, secondo {count[2]}, terzo {count[3]})" if links else ""),
             f"strategie di attacco e difesa: {len(props['strategies'])}"]
    if parties["client"] and parties["opponent"]:
        facts.append(f"parti: {parties['client']} e {parties['opponent'].rstrip('.')}")
    if props["dropped"]:
        facts.append(f"collegamenti scartati perché senza riscontro negli atti: {len(props['dropped'])}")
    if missing:
        facts.append(f"pagine o sezioni ancora da esaminare integralmente: {missing}")
    return "; ".join(facts)
