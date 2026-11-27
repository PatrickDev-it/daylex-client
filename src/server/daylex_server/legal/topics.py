"""The questions a studio asks every week, and the norms that answer them: one registry for the router, which
attaches a topic's norms when a request is about it, and for the drafting guides, whose documents rest on them.

Lexical search alone misses some (art. 641 c.p.c. says "ingiunge", never "decreto ingiuntivo"); every norm is still
looked up in the library, so a wrong one could only show a real article, never an invented one. The tests check that
every act named here is one the library builds."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .terms import DI_OPPOSITION

Norm = tuple[str, str]


@dataclass(frozen=True)
class Topic:
    norms: tuple[Norm, ...]
    pattern: re.Pattern[str] | None = None


def _topic(pattern: str | re.Pattern[str] | None, *norms: Norm) -> Topic:
    if isinstance(pattern, str):
        pattern = re.compile(pattern, re.IGNORECASE)
    return Topic(norms, pattern)


TOPICS: dict[str, Topic] = {
    "opposizione_di": _topic(DI_OPPOSITION, ("c.p.c.", "641"), ("c.p.c.", "645"), ("c.p.c.", "648"),
                             ("c.p.c.", "649"), ("c.p.c.", "653"), ("D.Lgs. 28/2010", "5-bis")),
    "ricorso_di": _topic(r"(?:ricorso|decreto)\s+(?:per\s+)?(?:decreto\s+)?ingiuntiv|provvisoria\s+esecuzion|"
                         r"provvisoriamente\s+esecutiv",
                         ("c.p.c.", "633"), ("c.p.c.", "642")),
    "prescrizione": _topic(r"prescri", ("c.c.", "2934"), ("c.c.", "2946"), ("c.c.", "2947"), ("c.c.", "2948")),
    "mora": _topic(r"messa\s+in\s+mora|costituzione\s+in\s+mora|diffida\s+ad\s+adempiere|payment\s+demand|"
                   r"formal\s+notice",
                   ("c.c.", "1219"), ("c.c.", "1454")),
    "risoluzione": _topic(r"risoluzione.{0,30}inadempi|inadempimento.{0,40}risol", ("c.c.", "1453"), ("c.c.", "1455")),
    # Phase A 28-11 p1-9b run_evals relazione_sei_temi: «recesso dal contratto di fornitura» found art. 123 of the
    # codice dei contratti pubblici and «penale per il ritardo» art. 1218 c.c.; the relazione cited neither 1373 nor 1382.
    "recesso": _topic(r"\brecess[oi]\b|\brecedere\b|\brecede\b", ("c.c.", "1373")),
    "penale": _topic(r"clausola\s+penale|\bpenal[ei]\s+(?:contrattual|convenzional|per\s+(?:il\s+)?ritard)|"
                     r"\b(?:la|una|le|della|delle|alla|alle|dalla|dalle)\s+penal[ei]\b",
                     ("c.c.", "1382"), ("c.c.", "1384")),
    "foro": _topic(r"foro\s+competent|competenza\s+(?:per\s+)?territori|foro\s+(?:esclusiv|convenzional)",
                   ("c.p.c.", "18"), ("c.p.c.", "19"), ("c.p.c.", "20"), ("c.p.c.", "29")),
    "caparra": _topic(r"caparra", ("c.c.", "1385"), ("c.c.", "1386")),
    "illecito": _topic(r"fatto\s+illecito|responsabilit\w+\s+extracontrattual|danno\s+non\s+patrimonial",
                       ("c.c.", "2043"), ("c.c.", "2059")),
    "interessi_moratori": _topic(r"interessi\s+moratori|ritard\w+\s+(?:nei\s+)?pagament|transazion\w+\s+commercial|"
                                 r"late\s+payment|unpaid\s+invoice",
                                 ("D.Lgs. 231/2002", "4"), ("D.Lgs. 231/2002", "5"), ("c.c.", "1224")),
    "interessi_legali": _topic(r"interessi\s+legali", ("c.c.", "1284")),
    "compensi": _topic(r"compens\w+.{0,30}avvocat|parametri\s+forensi|onorari\w*\s+(?:dell')?avvocat",
                       ("L. 247/2012", "13"), ("D.M. 55/2014", "4")),
    "contributo_unificato": _topic(r"contributo\s+unificato", ("D.P.R. 115/2002", "13")),
    "sfratto": _topic(r"sfratto", ("c.p.c.", "658"), ("c.p.c.", "663"), ("c.p.c.", "665"), ("c.p.c.", "667"),
                      ("L. 392/1978", "55")),
    "vizi_locazione": _topic(r"infiltrazion|vizi\w*.{0,30}(?:cosa\s+locat|locale|immobile\s+locat)|"
                             r"riparazion\w*.{0,40}(?:locat|conduttor)",
                             ("c.c.", "1575"), ("c.c.", "1578"), ("c.c.", "1581"), ("c.c.", "1584")),
    "mediazione": _topic(r"mediazione", ("D.Lgs. 28/2010", "5")),
    "negoziazione": _topic(r"negoziazione\s+assistita", ("D.L. 132/2014", "2"), ("D.L. 132/2014", "3")),
    "licenziamento": _topic(r"licenziament|dismiss|jobs\s+act", ("D.Lgs. 23/2015", "3"), ("D.Lgs. 23/2015", "4"),
                            ("L. 300/1970", "7"), ("c.c.", "2119")),
    "segreti": _topic(r"segret\w*\s+(?:commercial|industrial)|know-how|trade\s+secret", ("c.p.i.", "98"),
                      ("c.p.i.", "99")),
    "inibitoria_cpi": _topic(r"\binibitori|descrizione.{0,40}(?:c\.p\.i|prove|codice)|sequestr\w*.{0,40}c\.p\.i",
                             ("c.p.i.", "129"), ("c.p.i.", "131")),
    "cautelare": _topic(r"cautelar|art\.\s*700", ("c.p.c.", "669-bis"), ("c.p.c.", "700")),
    "concorrenza": _topic(r"concorrenza\s+sleale|storno\s+(?:di|dei)\s+dipendent", ("c.c.", "2598"), ("c.c.", "2600")),
    "onere_prova": _topic(r"onere\s+della\s+prova", ("c.c.", "2697"),),
    "termini_impugnazione": _topic(r"termin\w+.{0,40}(?:appell|impugna|cassazione)|"
                                   r"(?:appell|impugna)\w*.{0,40}termin",
                                   ("c.p.c.", "325"), ("c.p.c.", "327")),
    "vizi_vendita": _topic(r"vizi\w*.{0,30}(?:cosa\s+vendut|compravendit|vendita|merce|fornitur|prodott|bene)|"
                           r"denunci\w*\s+(?:dei\s+)?vizi|garanzia\s+per\s+(?:i\s+)?vizi",
                           ("c.c.", "1490"), ("c.c.", "1495")),
    "denuncia_tempestiva": _topic(r"denunci\w*\s+(?:\w+\s+){0,3}tempestiv|tempestivit\w*\s+(?:della\s+)?denunci",
                                  ("c.c.", "1495"), ("c.c.", "1667")),
    "appalto": _topic(r"appalt\w*.{0,60}(?:vizi|difformit|difett|collaud)|(?:vizi|difformit|difett)\w*.{0,60}appalt|"
                      r"\bappaltator|rovina.{0,40}(?:edifici|immobil)|gravi\s+difetti",
                      ("c.c.", "1667"), ("c.c.", "1668"), ("c.c.", "1669")),
    "responsabilita_enti": _topic(r"responsabilit\w+\s+amministrativ\w+\s+degli\s+enti|modell\w+\s+organizzativ|"
                                  r"231/2001",
                                  ("D.Lgs. 231/2001", "5"), ("D.Lgs. 231/2001", "6")),
    "sanzioni_amministrative": _topic(r"ordinanza[\s-]+ingiunzione|sanzion\w+\s+amministrativ",
                                      ("L. 689/1981", "22"), ("D.Lgs. 150/2011", "6")),
    "ricorso_di_prova": _topic(None, ("c.p.c.", "634"), ("c.p.c.", "641")),
    "incarico": _topic(None, ("c.c.", "2233")),
    "comparsa": _topic(None, ("c.p.c.", "167")),
    "replica": _topic(None, ("c.p.c.", "171-ter")),
}


def norms(*keys: str) -> tuple[Norm, ...]:
    """The norms of these topics, in order and once each: what a drafting guide rests on."""
    return tuple(dict.fromkeys(n for key in keys for n in TOPICS[key].norms))


def matched(text: str) -> list[tuple[Norm, ...]]:
    """The norms of every topic the text is about, topic by topic in the registry's order."""
    return [t.norms for t in TOPICS.values() if t.pattern is not None and t.pattern.search(text)]
