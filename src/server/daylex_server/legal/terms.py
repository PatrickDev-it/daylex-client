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
from contextlib import suppress
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..kit.constants import OPPOSIZIONE_DI_GIORNI, OPPOSIZIONE_DI_MAX_GIORNI, OPPOSIZIONE_DI_MIN_GIORNI
from ..kit.dates import DATE as _DATE
from ..kit.dates import parse_date as _parse
from ..kit.textmatch import sentence_spans
from .calendars import calendar_months, civil_days, ferial_label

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


def _term_end(start: date, limit: int, back: bool = False) -> tuple[date, str, str] | None:
    """The day a term of `limit` days from `start` ends without a suspension, how the block writes it, and what the
    ferial suspension would make of it: whether that applies is the lawyer's to judge. `back` for a term counted
    backwards from `start`. None where the calendar cannot say."""
    try:
        end, how = civil_days(start, limit, suspended=False, back=back)
        suspended = civil_days(start, limit, suspended=True, back=back)[0]
    except ValueError:
        return None
    plain = start + timedelta(-limit if back else limit)
    moved = "ultimo giorno non festivo prima del" if back else "primo giorno non festivo dopo il"
    moved = f", {moved} {plain:%d/%m/%Y}" if how["roll_days"] else ""
    ferial = f"; con la sospensione feriale, il {suspended:%d/%m/%Y}" if suspended != end else ""
    return end, f"{end:%d/%m/%Y}{moved}", ferial


def _ends(start: date, days: int, back: bool = False) -> set[date]:
    """Every day a term of `days` days from `start` may be said to end: by the plain count, as the calendar moves it,
    with the ferial suspension and without."""
    ends = {start + timedelta(-days if back else days)}
    with suppress(ValueError):
        ends |= {civil_days(start, days, suspended=held, back=back)[0] for held in (False, True)}
    return ends


def _period_end(start: date, count: int, unit: str) -> date | None:
    """The day `count` months or years («mesi», «anni») from `start` are complete; None past the calendar."""
    with suppress(ValueError):
        return calendar_months(start, count * (12 if unit[0] in "aA" else 1))
    return None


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
    among them. By the calendar's days, forwards or backwards («settanta giorni prima»), as `_ends` moves them; by
    its months and years, the day they are complete and the last whole day before it. Emphasis is read through:
    «nel termine di **70 giorni** prima dell'udienza»."""
    text = text.replace("*", "")
    starts =[day for day in filter(None, map(_parse, _DATE.finditer(text))) if day in given]
    ends: set[date] = set()
    for start in starts:
        for days in {_number(m[1]) for m in _ELAPSED.finditer(text)}:
            ends |= _ends(start, days)
        for days in {_number(m[1], _DURATION_WORDS) for m in _BEFORE.finditer(text)}:
            ends |= _ends(start, days, back=True)
        for count, unit in durations(text):
            if unit != "giorni" and (end := _period_end(start, count, unit)):
                ends |= {end, end - timedelta(1)}
    return ends


def counted_ends(text: str, given: Collection[date]) -> list[str]:
    """What each term of days the sentence states comes to by the calendar, where the sentence writes, on the term's
    side of its start, a day that is not given and is not that one: an end the 9B counted itself, and the way out of
    its refusal. The start is the given date written next after the term, else the last one before it. «60 giorni
    dalla pronuncia (12/01/2026) → scadenza 11/03/2026» went back twice with the same day, the verification ended in
    part and was asked a second time (task_bench verifica_notifica, rfc/115)."""
    text = text.replace("*", "")
    written = [(m.start(), day) for m in _DATE.finditer(text) if (day := _parse(m))]
    starts = [(at, day) for at, day in written if day in given]
    own = {day for _, day in written if day not in given}
    counts = [(m.end(), _number(m[1]), False) for m in _ELAPSED.finditer(text) if not _BACK.match(text, m.end())]
    counts += [(m.end(), _number(m[1], _DURATION_WORDS), True) for m in _BEFORE.finditer(text)]
    lines = []
    for at, days, back in sorted(counts):
        start = next((day for where, day in starts if where >= at), None) or next(
            (day for where, day in reversed(starts) if where < at), None)
        if start is None or not any(day < start if back else day > start for day in own):
            continue
        if (found := _term_end(start, days, back=back)) and found[0] not in {day for _, day in written}:
            lines.append(f"{days} giorni prima del {start:%d/%m/%Y} cadono il {found[1]}" if back else
                         f"{days} giorni dal {start:%d/%m/%Y} scadono il {found[1]}")
    return list(dict.fromkeys(lines))


def _counted_back(text: str) -> list[str]:
    """A line for each term the text counts backwards from a date («a comparire all'udienza del 15/04/2026,
    costituendosi settanta giorni prima»): the date written right after it, else the one date of its sentence. No
    rule tells the 9B which way a holiday moves such a term, and it was left to count the day itself."""
    lines = []
    for a, b in sentence_spans(text):
        sentence = text[a:b]
        dates = list(dict.fromkeys(filter(None, map(_parse, _DATE.finditer(sentence)))))
        for m in _BEFORE.finditer(sentence):
            named = _DATE.match(sentence, m.end())
            day = _parse(named) if named else dates[0] if len(dates) == 1 else None
            days = _number(m[1], _DURATION_WORDS)
            if day and (found := _term_end(day, days, back=True)):
                lines.append(f"- {days} giorni prima del {day:%d/%m/%Y}: il {found[1]}{found[2]}")
    return lines


def _counted_on(text: str) -> list[str]:
    """A line for each period of months or years the text counts from a date it writes («Durata: 36 mesi dal
    01/01/2025»), with both days it can mean. The 9B ended such a contract a year early (task_bench parere_recesso,
    rfc/115)."""
    lines = []
    for m in _FROM.finditer(text):
        named = _DATE.match(text, m.end())
        start = _parse(named) if named else None
        count = _number(m[1], _DURATION_WORDS)
        if start and (end := _period_end(start, count, m[2])):
            lines.append(f"- {count} {m[2].lower()} dal {start:%d/%m/%Y}: una durata che comincia quel giorno finisce "
                         f"il {end - timedelta(1):%d/%m/%Y}; un termine che decorre da quel giorno scade il "
                         f"{end:%d/%m/%Y}")
    return lines


def date_intervals(text: str, first: str = "", between: bool = True) -> str:
    """The days between the dates of a case, counted here: a 14B model miscounts "from 20/02 to 12/03", and
    whether a term was kept is often the whole case. The dates of `first` (the request, the reply) are kept first
    when there are more than MAX_DATES. Without `between`, only what the papers themselves count from a date: a term
    before a hearing, a duration in months."""
    found: list[date] = []
    for source in (first, text):
        for day in sorted(filter(None, map(_parse, _DATE.finditer(source)))):
            if day not in found:
                found.append(day)
    found = sorted(found[:MAX_DATES]) if between else []
    limits = sorted(set(term_limits(f"{_measured(first)}\n{text}")))

    def against(start: date, day: date) -> str:
        return " - " + ", ".join(_against(start, day, n) for n in limits) if limits else ""

    lines = [f"- dal {a:%d/%m/%Y} al {b:%d/%m/%Y}: {(b - a).days} giorni{against(a, b)}"
             for i, a in enumerate(found) for b in found[i + 1:] if 0 < (b - a).days <= 400]
    for due in deadline_dates(f"{first}\n{text}")[:3]:
        lines += [f"- {d:%d/%m/%Y} è OLTRE la scadenza del {due:%d/%m/%Y} ({(d - due).days} giorni dopo)"
                  for d in found if 0 < (d - due).days <= 400]
    whole = f"{first}\n{text}"
    lines += list(dict.fromkeys(_counted_back(whole) + _counted_on(whole)))[:MAX_DATES]
    if not lines:
        return ""
    return (f"{DAYS_BETWEEN} (calcolati in modo esatto: usa questi numeri e queste scadenze, non contare tu; un "
            "termine di N giorni è rispettato solo se i giorni trascorsi sono al massimo N, salvo che l'ultimo sia "
            "festivo):\n" + "\n".join(lines))


def counted_dates(text: str) -> set[date]:
    """The days the DAYS_BETWEEN block inside `text` writes: the case's own and the ends counted from them. What the
    server hands over as counted, its checks take as given: «durata di 36 mesi (fino al 31/12/2027)», the block's
    day, was refused in a parere and then written as «[data]» (task_bench parere_recesso, rfc/115)."""
    start = text.find(DAYS_BETWEEN)
    block = text[start:].split("\n\n", 1)[0] if start >= 0 else ""
    return set(filter(None, map(_parse, _DATE.finditer(block))))


_DURATION_WORDS = {
    "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8,
    "nove": 9, "dieci": 10, "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14, "quindici": 15,
    "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "venti": 20, "ventuno": 21, "ventidue": 22,
    "ventitré": 23, "ventiquattro": 24, "venticinque": 25, "trenta": 30, "quaranta": 40, "quarantacinque": 45,
    "trentasei": 36, "quarantotto": 48, "cinquanta": 50, "sessanta": 60, "settanta": 70, "ottanta": 80, "novanta": 90,
    "centoventi": 120, "centottanta": 180,
}
_NUMBER_WORDS = {word: _DURATION_WORDS[word] for word in (
    "tre", "cinque", "sette", "otto", "dieci", "quindici", "venti", "trenta", "quaranta", "sessanta", "novanta",
    "centoventi")}
_N = r"(\d{1,3}|" + "|".join(_NUMBER_WORDS) + r")"
_LIMIT = re.compile(r"(?:entro|termine\s+(?:perentorio\s+)?(?:di|dei)|nei|negli|ne(?:gli|i)\s+successivi|(?:supera\w*|oltre|rispett\w*)\s+(?:i|gli))\s+(?:i\s+|gli\s+)?"
                    + _N + r"\s+giorni", re.IGNORECASE)
_ELAPSED = re.compile(_N + r"\s+giorni", re.IGNORECASE)
_BACK = re.compile(r"\s+(?:liberi\s+)?prima\b", re.IGNORECASE)  # after a count of days: the term runs backwards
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
    """The terms of days the text sets from a date onwards; one counted backwards is `_counted_back`'s."""
    return [_number(m[1]) for m in _LIMIT.finditer(text) if not _BACK.match(text, m.end())]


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
# «Giorni liberi» leave out the last day too: that count is not made here.
_BEFORE = re.compile(_COUNT + r"giorni\s+prima\b(?:\s+(?:del(?:l[ao])?|dell['’]|di)\s*(?=\d))?", re.IGNORECASE)
_FROM = re.compile(_COUNT + r"(mes[ei]|ann[oi])\s+(?:(?:a\s+)?(?:decorrere|partire|far\s+data|decorrenti)\s+)?"
                   r"da(?:l|ll['’])\s*(?=\d)", re.IGNORECASE)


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
