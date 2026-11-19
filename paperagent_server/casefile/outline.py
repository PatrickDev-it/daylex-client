"""The map of a decision: its parts, its headings and whose voice each page carries.

On Cass. SU 38343/2014 (136 pages) the memo put in the Court's mouth the third ground of the Procuratore
generale (p. 8, "Con il terzo motivo si contesta il ritenuto assorbimento...") and never reached the ratio on
the counterfactual (p. 64, Terni 2009): the passages it was given all came from the "Fatto", where a judgment
retells the charges, the earlier decisions and the parties' grounds, and nothing told it so. A judgment says who
speaks in its own headings - "Fatto" / "Diritto" / "P.Q.M.", "6. Il ricorso del Procuratore Generale", "9. La
causalità" - and that needs no model to read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, NamedTuple

from ..kit.rules import COURT_SPEAKS
from ..kit.textmatch import collapse, sentence_spans, sentences, stems

# The parts of an Italian judgment, as a line of their own.
_FACT = r"fatto|in\s+fatto|ritenuto\s+in\s+fatto|svolgimento\s+del\s+processo|fatti\s+di\s+causa|premesso\s+in\s+fatto"
_LAW = (r"diritto|in\s+diritto|considerato\s+in\s+diritto|motivi\s+della\s+decisione|ragioni\s+della\s+decisione|"
        r"(?-i:OSSERVA)")
_ORDER = r"p\.\s?q\.\s?m\.?|per\s+questi\s+motivi"
_PART = re.compile(rf"(?im)^[ \t]*(?:(?P<fact>{_FACT})|(?P<law>{_LAW})|(?P<order>{_ORDER}))[ \t]*[.:]?[ \t]*$")
# "6. Il ricorso del Procuratore Generale." - a numbered title on a short line of its own, capitalised.
_HEADING = re.compile(r"(?m)^[ \t]*(\d{1,3})\.[ \t]+([A-ZÀ-Ý][^\n]{2,75}?)[ \t]*$")
_NOT_TITLE = re.compile(r"(?i)\bnat[oa]\s+a\b|,\s*$|\b(?:che|e|di|del|della|per|con|il|la|le|un|una)$")

# Whose voice a title of the "Fatto" announces.
_PARTY = re.compile(r"(?i)ricors|motiv|impugnaz|censur|doglian|appell(?:o|i)\s+(?:del|della|di|dell)|difes|memori|"
                    r"conclusion|controricors|requisitori|parte\s+civile|procurator")
_MERITS = re.compile(r"(?i)sentenz|pronunzi|pronunci|decisione\s+(?:di|del|della)|giudizio\s+di|primo\s+grado|"
                     r"tribunale|corte\s+d.(?:appello|assise)|gup|gip")
_CHARGE = re.compile(r"(?i)imputazion|capi\s+d|accus|contestazion")

FACT, LAW, ORDER, HEAD = "fatto", "diritto", "dispositivo", "intestazione"


@dataclass
class Section:
    start: int  # page where it begins
    offset: int  # character offset on that page
    part: str  # FACT / LAW / ORDER / HEAD
    title: str  # "6. Il ricorso del Procuratore Generale" or "" for the part itself
    voice: str  # who speaks: "la Corte", "parte: Il ricorso del Procuratore Generale", ...


def _voice(part: str, title: str) -> str:
    if part == LAW:
        return "la Corte"
    if part == ORDER:
        return "la Corte (dispositivo)"
    if part == HEAD:
        return "intestazione"
    if title and _PARTY.search(title):
        return f"parte ({title})"
    if title and _MERITS.search(title):
        return f"giudice di merito ({title})"
    if title and _CHARGE.search(title):
        return "accusa (imputazioni)"
    return "riassunto del processo"


def sections(pages: list[tuple[int, str]]) -> list[Section]:
    """The parts and titled sections of a decision, in order. [] when the text shows no part at all (then
    nothing can be said about who speaks)."""
    out: list[Section] = [Section(pages[0][0] if pages else 1, 0, HEAD, "", "intestazione")]
    part = HEAD
    seen_part = False
    for page, text in pages:
        marks: list[tuple[int, str, str]] = []
        for m in _PART.finditer(text):
            # "considerato" / "osserva" alone are a part only once the "Fatto" has been seen.
            if m.group("law") and m.group("law").lower().strip() in ("osserva", "considerato") \
                    and part != FACT:
                continue
            marks.append((m.start(), FACT if m.group("fact") else LAW if m.group("law") else ORDER, ""))
        for m in _HEADING.finditer(text):
            title = f"{m.group(1)}. {m.group(2).rstrip('.').strip()}"
            if not _NOT_TITLE.search(m.group(2)):
                marks.append((m.start(), "", title))
        for offset, new_part, title in sorted(marks):
            if new_part:
                if new_part == part and seen_part:
                    continue
                part, seen_part = new_part, True
                out.append(Section(page, offset, part, "", _voice(part, "")))
            elif seen_part:
                out.append(Section(page, offset, part, title, _voice(part, title)))
    return out if seen_part else []


def voice_at(secs: list[Section], page: int, offset: int = 0) -> Section | None:
    """The section in force at a point of the decision."""
    current = None
    for s in secs:
        if (s.start, s.offset) <= (page, offset):
            current = s
        else:
            break
    return current


def page_voices(secs: list[Section], pages: list[tuple[int, str]]) -> dict[int, list[Section]]:
    """{page: the sections that speak on it, in order}: the one in force at its top, then those that begin."""
    out: dict[int, list[Section]] = {}
    for page, _ in pages:
        top = voice_at(secs, page, 0)
        out[page] = ([top] if top else []) + [s for s in secs if s.start == page and s.offset > 0]
    return out


def is_court(section: Section | None) -> bool:
    return section is not None and section.part in (LAW, ORDER)


def label(section: Section | None) -> str:
    """"FATTO › 6. Il ricorso del Procuratore Generale - parla la parte, NON la Corte"."""
    if section is None:
        return ""
    where = {FACT: "FATTO", LAW: "DIRITTO", ORDER: "P.Q.M.", HEAD: "INTESTAZIONE"}[section.part]
    head = f"{where} › {section.title}" if section.title else where
    if is_court(section):
        return f"{head} – parla la Corte"
    if section.part == HEAD:
        return head
    return f"{head} – {section.voice}, NON la Corte"


def court_pages(secs: list[Section], pages: list[tuple[int, str]]) -> set[int]:
    """The pages where the Court speaks for at least part of the page."""
    voices = page_voices(secs, pages)
    return {p for p, ss in voices.items() if any(is_court(s) for s in ss)}


def map_note(label_: str, secs: list[Section], pages: list[tuple[int, str]], prompt: str = "",
             limit: int = 1800) -> str:
    """The table of contents of the decision, with who speaks: the request's sections first when it must be cut."""
    if not secs:
        return ""
    last = pages[-1][0] if pages else 0
    spans = []
    for i, s in enumerate(secs):
        end = secs[i + 1].start if i + 1 < len(secs) else last
        spans.append((s, end))
    words = set(stems(prompt, size=6, shortest=6))

    def line(s: Section, end: int) -> str:
        where = f"p. {s.start}" if end <= s.start else f"pp. {s.start}-{end}"
        if not s.title:
            what = {FACT: "FATTO: riassunto del processo, sentenze di merito e motivi delle parti – NON è la Corte",
                    LAW: "DIRITTO: la Corte decide e motiva", ORDER: "P.Q.M.: dispositivo",
                    HEAD: "intestazione"}[s.part]
            return f"{what} ({where})"
        who = "" if is_court(s) else f" [{s.voice.split(' (')[0]}]"
        return f"{s.title}{who} ({where})"

    ranked = sorted(range(len(spans)), key=lambda i: (
        bool(spans[i][0].title),  # the parts first
        -sum(w in spans[i][0].title.lower() for w in words), i))
    kept: set[int] = set()
    used = 0
    for i in ranked:
        text = line(*spans[i])
        if used + len(text) + 3 > limit:
            continue
        kept.add(i)
        used += len(text) + 3
    lines = [line(*spans[i]) for i in sorted(kept)]
    omitted = len(spans) - len(kept)
    head = f"MAPPA DI {label_} (dai titoli della sentenza: chi parla in ogni parte). {COURT_SPEAKS}"
    tail = f"\n(… altri {omitted} titoli)" if omitted else ""
    return head + "\n" + "\n".join(f"- {x}" for x in lines) + tail


# -- who a sentence reports -----------------------------------------------------------------------------------
# In its "Diritto" the Court also retells what the judges below held and what the parties argue: on p. 64 of
# Cass. SU 38343/2014 «La Corte torinese ipotizza il tempo di un anno ... in via puramente astratta» is the Sezioni
# Unite telling (and rejecting) the merit court's estimate; the matrix wrote «La Corte ipotizza un anno» and the
# memo gave the year to the Sezioni Unite. A page's section says the Court speaks; the subject of the sentence says
# whose reasoning it is. So it is read on the sentence: the same page carries both.

MERITS_VOICE, PARTY_VOICE = "giudice di merito", "parte"

_A = r"['’]\s?"
_ART = rf"(?:il|lo|la|i|gli|le|l{_A}|del|dello|della|dei|degli|delle|dell{_A}|al|alla|ai|agli|dal|dalla|dai)\s+"
# The seats of the courts below as a judgment names them ("la Corte torinese", "la Corte partenopea").
_SEATS = (r"torinese|milanese|ambrosiana|meneghina|genovese|veneziana|lagunare|triestina|bolognese|felsinea|"
          r"fiorentina|anconetana|perugina|romana|capitolina|aquilana|napoletana|partenopea|salernitana|barese|"
          r"leccese|potentina|catanzarese|reggina|messinese|peloritana|palermitana|catanese|etnea|nissena|"
          r"cagliaritana|sassarese|bresciana|trentina|bolzanina|campobassana|veronese|scaligera|padovana|sabauda")
_MERITS_NOUN = (
    rf"corte\s+(?:d{_A}appello|d{_A}assise(?:\s+d{_A}appello)?|territoriale|distrettuale|di\s+merito|di\s+secondo\s+grado|"
    rf"(?:{_SEATS})\b)(?:\s+di\s+[A-ZÀ-Ý][a-zà-ù]+)?"
    rf"|corte\s+di\s+giustizia\s+tributaria(?:\s+di\s+(?:primo|secondo)\s+grado)?"
    rf"|giudic[ei]\s+(?:di\s+merito|d{_A}appello|di\s+primo\s+grado|di\s+secondo\s+grado|a\s+quo|del\s+rinvio|"
    rf"territorial[ei]|distrettual[ei]|dell{_A}esecuzione)|prim[oi]\s+giudic[ei]"
    rf"|tribunale(?:\s+(?:di|del|della)\s+[A-ZÀ-Ý][a-zà-ù]+)?|(?:sentenza|pronunzia|pronuncia|decisione|ordinanza)\s+"
    rf"(?:impugnata|gravata|d{_A}appello|di\s+appello|di\s+primo\s+grado|di\s+merito)"
    # In the reasons, "la pronunzia" with a verb of reasoning is the decision under review ("La pronunzia dà atto
    # che ..."); "la sentenza n. 123 di questa Corte" has no verb right after it.
    rf"|(?:sentenza|pronunzia|pronuncia)(?=,?\s+(?:\w+\s+){{0,2}}?(?:enuncia|d[àa]\s+atto|afferm|riti[ee]n|consider|"
    rf"rammenta|spiega|osserv|evidenzi|argoment|esclud|ravvis|individu|condivid|confut|sottoline|ricostru|attribui)\w*)"
    rf"|c\.\s?t\.\s?[rp]\.|ctr\b|ctp\b|commissione\s+tributaria\s+(?:regionale|provinciale)|g\.\s?u\.\s?p\.|g\.\s?i\.\s?p\.")
_PARTY_NOUN = (rf"ricorrent[ei]|controricorrent[ei]|difes[ae](?:\s+(?:di|del|della|dell{_A})\s*\S+)?|procuratore\s+generale|"
               rf"p\.\s?g\.|pubblico\s+ministero|p\.\s?m\.|parti?\s+civil[ei]|imputat[oaie]|responsabile\s+civile|"
               rf"appellant[ei]|resistent[ei]|contribuente|agenzia\s+delle\s+entrate")
# What a party does with words: a sentence whose subject is a party but not one of these ("il ricorrente era
# tagliato fuori") states a fact about the party, not the party's thesis.
_PARTY_VERB = (r"\b(?:lament|deduc|dedott|censur|sosten|sostien|assum|assunt|contest|eccep|denunc|prospett|osserv|"
               r"rilev|afferm|chied|chiest|invoc|richiam|evidenzi|argoment|ritien|ritenut|dol|propon|propost|impugn|"
               r"insist|critic|obiett|segnal)\w*")
_LEAD = r"^\W*(?:(?:inoltre|peraltro|infatti|invece|poi|ancora|anche|tuttavia|quindi|dunque|pertanto|ebbene|ora|e|ma|né)\s+)?"
_PHRASE = r"(?:[^,;:]{0,100},\s*)?"  # "Forse consapevole della labilità dell'argomentazione, la Corte territoriale ..."
_GROUND = r"(?:con\s+(?:il|un|l['’]\s?)\s*(?:\w+\s+)?(?:motivo|mezzo|ricorso)\b[^,;:]{0,60}?,?\s*)"
_ACCORDING = r"(?:secondo|ad\s+avviso|a\s+(?:giudizio|parere|dire)|nella\s+prospettiva|per)\s+"
_MERITS_SUBJECT = re.compile(rf"(?i){_LEAD}{_PHRASE}(?:{_ACCORDING})?{_ART}(?P<who>{_MERITS_NOUN})")
_PARTY_SUBJECT = re.compile(rf"(?i){_LEAD}{_PHRASE}(?:{_GROUND})?(?:(?P<by>{_ACCORDING}))?{_ART}(?P<who>{_PARTY_NOUN})")
_IMPERSONAL = re.compile(rf"(?i){_LEAD}{_PHRASE}(?:{_GROUND})?si\s+(?:lament|deduc|censur|sostien|assum|contest|eccepisc|"
                         r"denunci|prospett|duol|invoc|critic)\w*|(?i:^\W*con\s+(?:il|un)\s+(?:\w+\s+)?motivo\b)")
# The Court judging the act it reports, in the same clause: "il giudice di merito ha correttamente valutato".
_JUDGED = re.compile(r"(?i)\b(?:ha|hanno|aveva|avevano|avrebbe|avrebbero)\s+\w+mente\b|"
                     r"\b(?:è|sono|risulta|appare)\s+(?:\w+\s+)?(?:viziat|erronea|errat|corrett|immun|censurabil|"
                     r"incensurabil|illogic|contraddittori|carent|lacunos|adeguat|congru|vulnerabil|apodittic)\w*|"
                     r"\bva\s+(?:annullat|cassat|confermat|censurat|riformat)\w*|\bmerit[ao]\b|\bnon\s+regge\b|"
                     r"\bresist\w*\s+alle?\s+censur|\bsi\s+(?:sottrae|è\s+sottratt\w*)\b|"
                     r"\bdovr(?:à|a|anno)\b")  # "il giudice di merito dovrà rimodulare": the Court's order


@dataclass(frozen=True)
class Speaker:
    kind: str  # MERITS_VOICE / PARTY_VOICE
    who: str  # as the sentence names it: "la Corte torinese", "il ricorrente"
    judged: bool = False  # the Court judges that act in the same clause ("ha correttamente valutato")


def speaker(sentence: str) -> Speaker | None:
    """Whose act or thesis the sentence tells, when it is not the Court's own: None when the Court speaks (no
    reported subject). Read on the subject of each clause, so "La Corte censura la sentenza impugnata, che ..."
    is the Court and "la Corte territoriale aggiunge" is not."""
    for clause in re.split(r"[;:]", sentence):
        if m := _MERITS_SUBJECT.match(clause):
            return Speaker(MERITS_VOICE, _subject(m), bool(_JUDGED.search(clause[m.end():])))
        if (m := _PARTY_SUBJECT.match(clause)) and (m.group("by") or re.search(_PARTY_VERB, clause[m.end():m.end() + 60])):
            return Speaker(PARTY_VOICE, _subject(m))
        if _IMPERSONAL.match(clause):
            return Speaker(PARTY_VOICE, "la parte ricorrente (motivo di ricorso)")
    return None


# A clause that opens with its own subject ("il nesso, invece, non è provato") is not the clause before it
# continued; one that opens with "senza", "ma", a gerund... is ("La Corte torinese ipotizza ...; senza considerare").
_OWN_SUBJECT = re.compile(rf"(?i)^\W*(?:(?:inoltre|peraltro|infatti|invece|poi|ancora|anche|tuttavia|quindi|dunque|"
                          rf"pertanto|ebbene|ora|e|ma|né)[\s,]+)?(?:il|lo|la|i|gli|le|l{_A}|questa|questo|queste|"
                          r"questi|tale|tali|nessun\w*|ciò|esso|essa)\s?\w")


def speaker_of(sentence: str, part: str) -> Speaker | None:
    """Who speaks in the clause of `sentence` that carries `part` (an entry taken from it): the clause's own
    subject, or the subject of the clauses before it when it has none."""
    clauses = re.split(r"[;:]", sentence)
    words = set(stems(part))
    best = max(range(len(clauses)), key=lambda i: len(words & set(stems(clauses[i]))))
    for clause in reversed(clauses[:best + 1]):
        if who := speaker(clause):
            return who
        if _OWN_SUBJECT.match(clause):
            return None
    return None


ANCHORED = 0.5  # of a text's words a sentence must carry to be the sentence the text takes up


class Anchor(NamedTuple):
    sentence: str  # the decision's sentence the text takes up, one line
    share: float  # of the text's words it carries
    page: int
    offset: int  # where the sentence starts on its page


def anchor(text: str, pages: dict[int, str], page: int, around: tuple[int, ...] = (0, -1, 1)) -> Anchor:
    """The sentence of the page (or of the pages `around` it) that says what the text says: a matrix entry, a
    sentence of the document citing the page. A sentence runs to its full stop, so a clause keeps the subject of
    the clauses before it ("La Corte torinese ipotizza ...; senza considerare il contesto")."""
    words = set(stems(text))
    best = Anchor("", 0.0, page, 0)
    if not words:
        return best
    for p in (page + d for d in around):
        flat = pages.get(p, "").replace("\n", " ")  # same offsets, sentences across the lines
        begins = 0
        for start, end in sentence_spans(flat):
            if start and not flat[:start].rstrip().endswith((";", ":")):
                begins = start
            share = len(words & set(stems(flat[begins:end]))) / len(words)
            if share > best.share:
                best = Anchor(collapse(flat[begins:end]), share, p, begins)
    return best


def names_judge(text: str) -> bool:
    """Whether the text names a judge below ("Corte di merito", "il Tribunale di Torino"), not a party."""
    return bool(re.search(rf"(?i)\b(?:{_MERITS_NOUN})", text)) and not re.search(rf"(?i)\b(?:{_PARTY_NOUN})", text)


def _subject(m: re.Match[str]) -> str:
    """"Forse ..., la Corte territoriale" -> "la Corte territoriale"; "ad avviso del giudice" -> "il giudice"."""
    article = re.search(rf"(?i)({_ART})(?=\S*\s*$)", m.string[:m.start("who")])
    art = (article.group(1) if article else "").strip().lower()
    art = {"del": "il", "dello": "lo", "della": "la", "dei": "i", "degli": "gli", "delle": "le", "al": "il",
           "alla": "la", "ai": "i", "agli": "gli", "dal": "il", "dalla": "la", "dai": "i"}.get(art, art)
    if art.startswith(("dell", "l'", "l’")):
        art = "l'"
    return f"{art} {m.group('who')}".replace("' ", "'").strip() if art else m.group("who")


def reported(text: str, most: int = 3) -> list[Speaker]:
    """The others whose acts or theses the text retells, once each, in order."""
    out: dict[str, Speaker] = {}
    for s in sentences(collapse(text)):  # a PDF page breaks its sentences at every line
        if (who := speaker(s)) and who.who.lower() not in out:
            out[who.who.lower()] = who
    return list(out.values())[:most]


def passage_label(secs: list[Section], page: int, text: str, offset: int = 0) -> str:
    """The voice of a passage: its section's, and - where the Court speaks - whom it retells there.
    "DIRITTO › 11. ... – parla la Corte (riferisce anche: la Corte torinese – giudice di merito)"."""
    head = label(voice_at(secs, page, offset)) if secs else ""
    if not head or not is_court(voice_at(secs, page, offset)):
        return head
    others = reported(text)
    if not others:
        return head
    return head + " (riferisce anche: " + "; ".join(f"{s.who} – {s.kind}" for s in others) + ")"


def summary(secs: list[Section]) -> dict[str, Any]:
    return {"sections": len(secs), "law_from": next((s.start for s in secs if s.part == LAW and not s.title), 0)}
