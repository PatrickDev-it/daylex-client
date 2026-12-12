"""Procedural deadlines computed here, not by the model: date arithmetic is where a 14B model slips,
and a wrong deadline is the costliest mistake a studio can make.

Rules applied:
- the day of notification is not counted (art. 155, primo comma, c.p.c.);
- the versioned calendar owns ferial suspension and public holidays; applicability remains conditional;
- a deadline falling on a Sunday, a Saturday or a public holiday moves to the next working day
  (art. 155, quarto e quinto comma, c.p.c.).
"""

from __future__ import annotations

import re
from collections.abc import Collection
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..kit.constants import OPPOSIZIONE_DI_GIORNI, OPPOSIZIONE_DI_MAX_GIORNI, OPPOSIZIONE_DI_MIN_GIORNI
from ..kit.dates import DATE as _DATE
from ..kit.dates import parse_date as _parse
from ..kit.textmatch import sentence_spans
from .calendars import civil_days, ferial_label

_NOTIFIED = re.compile(r"notific\w*", re.IGNORECASE)
DI_OPPOSITION = re.compile(r"\A(?=.*\bdecret\w*\s+ingiuntiv)(?=.*\boppo)|\bd\.i\..{0,60}\boppo|"
                           r"\boppo\w*.{0,40}\bd\.i\.", re.IGNORECASE | re.DOTALL)


ROME = ZoneInfo("Europe/Rome")


def today() -> str:
    """Today in Italy, as the prompts and the checks write dates. A server clock in UTC would date a request made
    between midnight and 2 a.m. the day before, and every term counted from it one day off."""
    return datetime.now(ROME).strftime("%d/%m/%Y")


def deadline(start: date, days: int, august: bool = False) -> date:
    """Ordinary civil forward-day calculation, conditional on its applicability."""
    return civil_days(start, days, suspended=not august)[0]


MAX_DATES = 8
DAYS_BETWEEN = "GIORNI TRA LE DATE DEL CASO"  # the heading of date_intervals, which a task names to the 9B


def _term_end(start: date, limit: int) -> tuple[date, str, str] | None:
    """The day a term of `limit` days from `start` ends without a suspension, how the block writes it, and what the
    ferial suspension would make of it: whether that applies is the lawyer's to judge. None where the calendar
    cannot say."""
    try:
        end, how = civil_days(start, limit, suspended=False)
        suspended = deadline(start, limit)
    except ValueError:
        return None
    moved = f", primo giorno non festivo dopo il {start + timedelta(limit):%d/%m/%Y}" if how["roll_days"] else ""
    ferial = f"; con la sospensione feriale, il {suspended:%d/%m/%Y}" if suspended != end else ""
    return end, f"{end:%d/%m/%Y}{moved}", ferial


def _against(start: date, day: date, limit: int) -> str:
    """How `day` stands to a term of `limit` days from `start`, always with the day the term ends. Told only «72
    giorni - OLTRE il termine di 60 giorni», the 9B counted the end itself (11/03/2026 for 13/03/2026); told the end
    only where no holiday moved it, it borrowed the end of the line's other term (23/02/2026, the fortieth day, for
    a sixtieth that fell on a Sunday). Either way the check refused the date until the run stuck (task_bench
    verifica_notifica, rfc/115)."""
    found = _term_end(start, limit)
    if found is None:
        return ("entro" if (day - start).days <= limit else "OLTRE") + f" il termine di {limit} giorni"
    end, written, ferial = found
    if day <= end:
        return f"entro il termine di {limit} giorni (che scade il {written}{ferial})"
    return f"OLTRE il termine di {limit} giorni (scaduto il {written}, {(day - end).days} giorni prima{ferial})"


def shown_deadlines(text: str, given: Collection[date]) -> set[date]:
    """The days a sentence reaches by a term it states from a given date it writes («il termine di 60 giorni dal
    12/01/2026 scadeva il 13/03/2026»): the count is shown, as a sum of stated amounts is, and a wrong one is not
    among them. By the calendar's days, and as `_term_end` moves them, with the suspension and without."""
    starts = [day for day in filter(None, map(_parse, _DATE.finditer(text))) if day in given]
    ends: set[date] = set()
    for start in starts:
        for days in {_number(m[1]) for m in _ELAPSED.finditer(text)}:
            ends.add(start + timedelta(days))
            if found := _term_end(start, days):
                ends |= {found[0], deadline(start, days)}
    return ends


def date_intervals(text: str, first: str = "") -> str:
    """The days between the dates of a case, counted here: a 14B model miscounts "from 20/02 to 12/03", and
    whether a term was kept is often the whole case. The dates of `first` (the request, the reply) are kept first
    when there are more than MAX_DATES."""
    found: list[date] = []
    for source in (first, text):
        for day in sorted(filter(None, map(_parse, _DATE.finditer(source)))):
            if day not in found:
                found.append(day)
    found = sorted(found[:MAX_DATES])
    limits = sorted(set(term_limits(f"{_measured(first)}\n{text}")))

    def against(start: date, day: date) -> str:
        return " - " + ", ".join(_against(start, day, n) for n in limits) if limits else ""

    lines = [f"- dal {a:%d/%m/%Y} al {b:%d/%m/%Y}: {(b - a).days} giorni{against(a, b)}"
             for i, a in enumerate(found) for b in found[i + 1:] if 0 < (b - a).days <= 400]
    for due in deadline_dates(f"{first}\n{text}")[:3]:
        lines += [f"- {d:%d/%m/%Y} è OLTRE la scadenza del {due:%d/%m/%Y} ({(d - due).days} giorni dopo)"
                  for d in found if 0 < (d - due).days <= 400]
    if not lines:
        return ""
    return (f"{DAYS_BETWEEN} (calcolati in modo esatto: usa questi numeri e queste scadenze, non contare tu; un "
            "termine di N giorni è rispettato solo se i giorni trascorsi sono al massimo N, salvo che l'ultimo sia "
            "festivo):\n" + "\n".join(lines))


_DURATION_WORDS = {
    "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8,
    "nove": 9, "dieci": 10, "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14, "quindici": 15,
    "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "venti": 20, "ventuno": 21, "ventidue": 22,
    "ventitré": 23, "ventiquattro": 24, "venticinque": 25, "trenta": 30, "quaranta": 40, "quarantacinque": 45,
    "cinquanta": 50, "sessanta": 60, "novanta": 90, "centoventi": 120, "centottanta": 180,
}
_NUMBER_WORDS = {word: _DURATION_WORDS[word] for word in (
    "tre", "cinque", "sette", "otto", "dieci", "quindici", "venti", "trenta", "quaranta", "sessanta", "novanta",
    "centoventi")}
_N = r"(\d{1,3}|" + "|".join(_NUMBER_WORDS) + r")"
_LIMIT = re.compile(r"(?:entro|termine\s+(?:perentorio\s+)?(?:di|dei)|nei|negli|ne(?:gli|i)\s+successivi|(?:supera\w*|oltre|rispett\w*)\s+(?:i|gli))\s+(?:i\s+|gli\s+)?"
                    + _N + r"\s+giorni", re.IGNORECASE)
_ELAPSED = re.compile(_N + r"\s+giorni", re.IGNORECASE)
_KEPT = re.compile(r"[^.;\n]*\b(?:rispettat\w*|tempestiv\w*|nei\s+termini|entro\s+il\s+termine|in\s+tempo)\b[^.;\n]*",
                   re.IGNORECASE)
_NOT_KEPT = re.compile(r"\bnon\b|\boltre\b|tardiv|scadut|decadut|decade|superat|fuori\s+termine", re.IGNORECASE)


def _number(word: str, words: dict[str, int] = _NUMBER_WORDS) -> int:
    return int(word) if word.isdigit() else words[word.lower()]


_DUE = re.compile(r"(?:entro\s+(?:e\s+non\s+oltre\s+)?il|scadenza(?:\s+(?:del|il|al))?:?|termine\s+(?:del|ultimo\s+del))\s+"
                  r"(?=\d)", re.IGNORECASE)


def deadline_dates(text: str) -> list[date]:
    """The dates the case sets as deadlines ("consegna entro il 15/02/2026", "Scadenza: 31/03/2026")."""
    out: list[date] = []
    for m in _DUE.finditer(text):
        d = _DATE.match(text, m.end())
        if d and (day := _parse(d)) is not None and day not in out:
            out.append(day)
    return out


def fix_day_counts(text: str) -> tuple[str, int]:
    """In a sentence with two dates and one count of days between them, the count made right ("il 12/03/2026,
    25 giorni dopo la consegna del 20/02/2026" -> 20 giorni). Returns the text, fixed in place (its lines and
    spaces as they were), and the number of fixes."""
    fixes = 0
    for start, end in reversed(sentence_spans(text)):
        sentence = text[start:end]
        dates = list(dict.fromkeys(filter(None, map(_parse, _DATE.finditer(sentence)))))
        limits = [m.span() for m in _LIMIT.finditer(sentence)]
        counts = [m for m in _ELAPSED.finditer(sentence) if not any(a <= m.start() < b for a, b in limits)]
        if len(dates) == 2 and len(counts) == 1 and not re.search(r"[+=]|\bpiù\b", sentence):
            right = abs((dates[1] - dates[0]).days)
            m = counts[0]
            if _number(m[1]) != right:
                text = f"{text[:start + m.start(1)]}{right}{text[start + m.end(1):]}"
                fixes += 1
    return text, fixes


def term_limits(text: str) -> list[int]:
    return [_number(m[1]) for m in _LIMIT.finditer(text)]


_GIVEN = re.compile(r"\bcon\s+(?:un\s+)?termine\s+di\b|\b(?:assegn\w+|conced\w+|dando|dare)\s+(?:\w+\s+)?(?:un\s+)?termine\b|"
                    r"\btermine\s+per\s+(?:pagare|adempiere|provvedere|rispondere)\b|\bperch[eé]\s+\w+\s+entro\b|"
                    r"\bdal\s+ricevimento\b|\bdalla\s+(?:ricezione|presente)\b|\bda\s+oggi\b", re.IGNORECASE)


def _measured(request: str) -> str:
    """The request without the sentences that give a term for what is to come: it runs from the receipt of what is
    being written, from no date of the case. «Prepara una diffida … con un termine di 15 giorni» had the block write
    «termine di 15 giorni (scaduto il 25/03/2025…)» from each invoice's date, and the 9B wrote those days as the
    days the payments fell due, until the run stuck (task_bench diffida_fatture, rfc/115)."""
    return "\n".join(part for part in re.split(r"[.;\n]", request) if not _GIVEN.search(part))


def kept_term_contradiction(text: str) -> str | None:
    """A text that says a term was kept while the days it states exceed that term ("20 giorni dopo ... il termine
    di 8 giorni è rispettato"): the description of the error, or None."""
    limits = [(m.span(), _number(m[1])) for m in _LIMIT.finditer(text)]
    if not limits:
        return None
    inside = [span for span, _ in limits]
    elapsed = [_number(m[1]) for m in _ELAPSED.finditer(text)
               if not any(a <= m.start() < b for a, b in inside)]
    if not elapsed or not any(not _NOT_KEPT.search(s[0]) for s in _KEPT.finditer(text)):
        return None
    limit = min(n for _, n in limits)
    if max(elapsed) > limit:
        return f"sono trascorsi {max(elapsed)} giorni, oltre il termine di {limit} giorni: il termine NON è rispettato"
    return None


def numeric(text: str) -> str | None:
    """"3 settembre 2026" as "03/09/2026" when the text is just that date, else None."""
    m = _DATE.fullmatch(text.strip())
    parsed = _parse(m) if m and m[4] else None
    return f"{parsed:%d/%m/%Y}" if parsed else None


_DAYS_AGO = "|".join(sorted(_DURATION_WORDS, key=len, reverse=True))
_RELATIVE = re.compile(r"\b(?:(oggi|stamattina|stamani|stamane)|(l'altro\s*ieri|altroieri)|(ieri)|"
                       rf"(\d{{1,2}}|{_DAYS_AGO})\s+giorni\s+fa|(settimana\s+scors\w*|scors\w+\s+settimana|"
                       r"(?:lo|la)\s+scors[oa]\s+\w+))\b", re.IGNORECASE)
_ISSUED = re.compile(r"(?:\b(?:decret|ricors|sentenz|ordinanz|provvediment|ingiunzion)\w*[^.;:\n]{0,40}?"
                     r"(?:\bdel|\bdell'|\bin\s+data)|\b(?:emess|deposit|pronunciat|pubblicat|firmat)\w*[^.;:\n]{0,40}?"
                     r"(?:\bil|\bdel|\bdell'|\bin\s+data))\s*$", re.IGNORECASE)
_CLAUSE_END = re.compile(r"[.;:!?\n]")
_SENTENCE_END = re.compile(r"(?<!S\.r\.l)(?<!S\.p\.A)[.!?](?=\s)|\n")
_SAID_NEAR = 40


def _days_ago(m: re.Match[str]) -> int | None:
    if m[1]:
        return 0
    if m[2]:
        return 2
    if m[3]:
        return 1
    return _number(m[4], _DURATION_WORDS) if m[4] else None


def _said_day(m: re.Match[str], today: str) -> tuple[date, str] | None:
    """The day a "ieri" names, counted back from `today` (dd/mm/YYYY); None when either is unknown."""
    back, read = _days_ago(m), _DATE.fullmatch(today)
    start = _parse(read) if read and read[2] else None
    if back is None or start is None:
        return None
    day = start - timedelta(days=back)
    return day, f"{day:%d/%m/%Y}"


def _notification_date(text: str, today: str = "") -> tuple[date, str] | None:
    """The day of the notification and its date as written: the date right after "notifica" in the same sentence,
    else a "ieri" right after it in the same clause, else the date or the "ieri" just before it. A date that is the
    decree's own ("decreto del 05/01/2026") is not the notification's; a "ieri" without `today` is no date."""
    for n in _NOTIFIED.finditer(text):
        window = text[n.end():n.end() + 80]
        sentence = window.replace("S.r.l.", "S_r_l_").replace("S.p.A.", "S_p_A_").split(".")[0]
        after = _DATE.search(sentence)
        clause = _CLAUSE_END.split(sentence)[0][:_SAID_NEAR]
        said = _RELATIVE.search(clause)
        if said and (after is None or said.start() < after.start()):
            return _said_day(said, today)
        if after and not _ISSUED.search(sentence[:after.start()]):
            return (parsed, after[0]) if (parsed := _parse(after)) else None
        if after:
            continue
        lead = max(0, n.start() - 60)
        lead = max([lead, *(e.end() for e in _SENTENCE_END.finditer(text, lead, n.start()))])
        candidates = [*_DATE.finditer(text, lead, n.start()),
                      *_RELATIVE.finditer(text, max(lead, n.start() - _SAID_NEAR), n.start())]
        if not candidates:
            continue
        closest = max(candidates, key=lambda c: c.start())
        if closest.re is _RELATIVE:
            return _said_day(closest, today)
        if _ISSUED.search(text[max(0, closest.start() - 60):closest.start()]):
            continue
        return (parsed, closest[0]) if (parsed := _parse(closest)) else None
    return None


_LABOUR = re.compile(r"rapporto\s+di\s+lavoro|lavorat(?:or|ric)\w*|giudice\s+del\s+lavoro|sezione\s+lavoro|"
                     r"controversi\w+\s+di\s+lavoro|credit\w+\s+di\s+lavoro|retribu\w+|\bTFR\b|trattamento\s+di\s+fine\s+"
                     r"rapporto|busta\s+paga|\b409\s+c\.p\.c", re.IGNORECASE)


def computed(prompt: str, notices: str = "", today: str = "") -> str:
    """The TERMINI CALCOLATI block for the request, or "". `notices` is the text of the attached decree and
    relata di notifica: the user asks "entro quando ci opponiamo?" and the date is on the relata. `today`
    (dd/mm/YYYY) dates a notification the request says happened "ieri"."""
    if not DI_OPPOSITION.search(prompt):
        return ""
    if (found := _opposition(prompt, notices, today)) is None:
        return (f"TERMINI (dal server): l'opposizione a decreto ingiuntivo si propone entro {OPPOSIZIONE_DI_GIORNI} "
                f"giorni dalla NOTIFICA del decreto (art. 641 c.p.c.; il giudice può ridurli fino a "
                f"{OPPOSIZIONE_DI_MIN_GIORNI} o aumentarli fino a {OPPOSIZIONE_DI_MAX_GIORNI} giorni). I "
                "trenta giorni dal deposito del ricorso nell'art. 641 sono il tempo del giudice per emettere il "
                "decreto, non il termine per opporsi.")
    written, due, labour = found
    applied = ("Già applicata la proroga al primo giorno non festivo (art. 155 c.p.c.); nessuna sospensione feriale: "
               "materia di lavoro (art. 3 L. 742/1969)." if labour else
               f"Già applicate la sospensione feriale {ferial_label(due.year)} (L. 742/1969; non vale nelle cause di lavoro) e la "
               "proroga al primo giorno non festivo (art. 155 c.p.c.).")
    return (f"TERMINI CALCOLATI (dal server, non ricalcolarli): opposizione a decreto ingiuntivo, "
            f"{OPPOSIZIONE_DI_GIORNI} giorni dalla "
            f"notifica del {written} (art. 641 c.p.c.) - scadenza {due:%d/%m/%Y}. {applied} Il giudice può aver "
            f"ridotto o aumentato il termine nel decreto. Calcolo condizionato: verificare notifica, "
            "regime applicabile, eccezioni e sospensioni straordinarie; non è prova di deposito o notifica.")


def computed_deadline(prompt: str, notices: str = "", today: str = "") -> date | None:
    """The opposition deadline `computed` writes, or None when it computes none."""
    return found[1] if (found := _opposition(prompt, notices, today)) else None


def _opposition(prompt: str, notices: str, today: str) -> tuple[str, date, bool] | None:
    """The notification date as written, the deadline and whether it is a labour case; None without a date."""
    if not DI_OPPOSITION.search(prompt):
        return None
    if TERM_SET_BY_JUDGE.search(prompt + "\n" + notices):
        return None
    first = _notification_date(prompt, today)
    attached = _notification_date(notices) if notices else None
    if first and attached and first[0] != attached[0]:
        return None
    found = first or attached
    candidates = {c[0] for m in _NOTIFIED.finditer(prompt + "\n" + notices)
                  if (c := _notification_date((prompt + "\n" + notices)[m.start():m.end() + 80], today))}
    if len(candidates) > 1:
        return None
    if found is None or found[0] < date(2009, 7, 4):
        return None
    labour = bool(_LABOUR.search(prompt) or (notices and _LABOUR.search(notices)))
    try:
        return found[1], deadline(found[0], OPPOSIZIONE_DI_GIORNI, august=labour), labour
    except ValueError:
        return None


TERM_SET_BY_JUDGE = re.compile(r"termin\w*[^.\n]{0,60}?(?:ridott|ridur|abbreviat|aumentat|prorogat|divers|fissat|"
                               r"assegnat)|(?:ridott|abbreviat|aumentat|fissat|assegnat)\w*[^.\n]{0,40}?termin",
                               re.IGNORECASE)


_COUNT = r"(?<![\w/.,])(\d{1,3}|" + "|".join(sorted(_DURATION_WORDS, key=len, reverse=True)) + r")\s+"
_DURATION = re.compile(_COUNT + r"(giorn[oi]|gg|mes[ei]|ann[oi])\b", re.IGNORECASE)
_INSTALMENTS = re.compile(_COUNT + r"(mensilità|rat[ae])\b", re.IGNORECASE)


def _counted(text: str, pattern: re.Pattern[str], units: dict[str, str]) -> dict[tuple[int, str], str]:
    found: dict[tuple[int, str], str] = {}
    for m in pattern.finditer(text):
        found.setdefault((_number(m[1], _DURATION_WORDS), units[m[2][0].lower()]), m[0])
    return found


def durations(text: str) -> dict[tuple[int, str], str]:
    """Every "15 giorni", "quindici giorni", "6 mesi", "un anno" of the text, by (number, unit), as written."""
    return _counted(text, _DURATION, {"g": "giorni", "m": "mesi", "a": "anni"})


def instalments(text: str) -> dict[tuple[int, str], str]:
    """A number of payments or months of pay, retaining its unit and original wording."""
    return _counted(text, _INSTALMENTS, {"r": "rate", "m": "mensilità"})
