"""The acts the library holds and the ways Italian lawyers cite them.

Only sources admitted by the Coortek source registry (gate G8) are listed: Normattiva open data
(the "Codici" collection plus single acts fetched article by article from its open-data API) and
the Corte costituzionale open data. SentenzeWeb (Cassazione) is excluded by its terms of use, so
Cassazione rulings are never in the library and can never be cited as verified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The build stores an article by its number and suffix, the library looks it up the same way.
SUFFIXES = ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies", "decies")
_LATIN = (*SUFFIXES, *"semel undecies duodecies terdecies quaterdecies quinquiesdecies sexiesdecies "
          "septiesdecies octiesdecies noviesdecies vicies tricies quadragies quinquagies sexagies "
          "septuagies octogies nonagies centies".split())
NUMBER_PATTERN = (r"\d+(?:[ \t.-]?(?:" + "|".join(sorted(_LATIN, key=len, reverse=True))
                  + r")(?:[ \t-]?(?:" + "|".join(_LATIN) + r"))?)?(?:\.\d+)*")


def num_key(label: str) -> str:
    """"Art. 2-bis." -> "2bis": the form articles are stored and looked up by."""
    value = re.sub(r"^\s*art(?:icolo)?\.?\s*", "", label, flags=re.IGNORECASE).strip().rstrip(".")
    # Never collapse an unfamiliar suffix onto another article's integer identity.
    return re.sub(r"[\s-]|\.(?=[a-z])", "", value, flags=re.IGNORECASE).lower()


@dataclass(frozen=True)
class Code:
    """A code in the Normattiva "Codici" collection, found by the folder name of its file."""

    key: str                 # how it is cited after the article number: "c.c."
    title: str
    folder: str              # "REGIO DECRETO_19420316_262"
    aliases: tuple[str, ...]  # regex fragments that name it in a citation
    part: str | None = None  # attachment prefix when the code is an annex of the decree


CODES: tuple[Code, ...] = (
    Code("c.c.", "Codice civile", "REGIO DECRETO_19420316_262",
         (r"c\.\s?c\.", r"cod\.\s?civ\.", r"codice\s+civile"), "CODICE CIVILE"),
    Code("disp. prel. c.c.", "Disposizioni sulla legge in generale", "REGIO DECRETO_19420316_262",
         (r"disp\.\s?prel\.(?:\s?c\.\s?c\.)?", r"preleggi"), "Disposizioni sulla legge in generale"),
    Code("disp. att. c.c.", "Disposizioni di attuazione del codice civile", "REGIO DECRETO_19420330_318",
         (r"disp\.\s?att\.\s?c\.\s?c\.",), "Disposizioni per l'attuazione del Codice Civile e disposizioni transitorie"),
    Code("c.p.c.", "Codice di procedura civile", "REGIO DECRETO_19401028_1443",
         (r"c\.\s?p\.\s?c\.", r"cod\.\s?proc\.\s?civ\.", r"codice\s+di\s+procedura\s+civile"),
         "CODICE DI PROCEDURA CIVILE"),
    Code("disp. att. c.p.c.", "Disposizioni di attuazione del codice di procedura civile",
         "REGIO DECRETO_19411218_1368", (r"disp\.\s?att\.\s?c\.\s?p\.\s?c\.",),
         "DISPOSIZIONI DI ATTUAZIONE DEL CODICE DI PROCEDURA CIVILE"),
    Code("c.p.", "Codice penale", "REGIO DECRETO_19301019_1398",
         (r"c\.\s?p\.(?!\s?[cpa]\.)", r"cod\.\s?pen\.", r"codice\s+penale"), "Codice Penale"),
    Code("c.p.p.", "Codice di procedura penale", "DECRETO DEL PRESIDENTE DELLA REPUBBLICA_19880922_447",
         (r"c\.\s?p\.\s?p\.", r"cod\.\s?proc\.\s?pen\.", r"codice\s+di\s+procedura\s+penale")),
    Code("disp. att. c.p.p.", "Norme di attuazione del codice di procedura penale", "DECRETO LEGISLATIVO_19890728_271",
         (r"disp\.\s?att\.\s?c\.\s?p\.\s?p\.",), "Norme"),
    Code("c.d.s.", "Codice della strada", "DECRETO LEGISLATIVO_19920430_285",
         (r"c\.\s?d\.\s?s\.", r"codice\s+della\s+strada")),
    Code("cod. consumo", "Codice del consumo", "DECRETO LEGISLATIVO_20050906_206",
         (r"cod(?:ice)?\.?\s+(?:del\s+)?consumo",)),
    Code("cod. privacy", "Codice in materia di protezione dei dati personali", "DECRETO LEGISLATIVO_20030630_196",
         (r"cod(?:ice)?\.?\s+(?:della\s+)?privacy", r"codice\s+in\s+materia\s+di\s+protezione\s+dei\s+dati\s+personali")),
    Code("c.p.a.", "Codice del processo amministrativo", "DECRETO LEGISLATIVO_20100702_104",
         (r"c\.\s?p\.\s?a\.", r"codice\s+del\s+processo\s+amministrativo"),
         "Allegato 1 Codice del processo amministrativo"),
    Code("CAD", "Codice dell'amministrazione digitale", "DECRETO LEGISLATIVO_20050307_82",
         (r"CAD\b", r"codice\s+dell'amministrazione\s+digitale")),
    Code("cod. contratti pubblici", "Codice dei contratti pubblici", "DECRETO LEGISLATIVO_20230331_36",
         (r"codice\s+dei\s+contratti\s+pubblici", r"codice\s+(?:degli\s+)?appalti")),
    Code("CCII", "Codice della crisi d'impresa e dell'insolvenza", "DECRETO LEGISLATIVO_20190112_14",
         (r"CCII\b", r"codice\s+della\s+crisi(?:\s+d'impresa)?")),
    Code("cod. ass.", "Codice delle assicurazioni private", "DECRETO LEGISLATIVO_20050907_209",
         (r"cod\.\s?ass\.", r"codice\s+delle\s+assicurazioni(?:\s+private)?")),
    Code("cod. nav.", "Codice della navigazione", "REGIO DECRETO_19420330_327",
         (r"c(?:od)?\.\s?nav\.", r"codice\s+della\s+navigazione"), "Codice della navigazione"),
    Code("cod. beni culturali", "Codice dei beni culturali e del paesaggio", "DECRETO LEGISLATIVO_20040122_42",
         (r"codice\s+dei\s+beni\s+culturali",)),
    Code("cod. ambiente", "Norme in materia ambientale", "DECRETO LEGISLATIVO_20060403_152",
         (r"codice\s+dell'ambiente", r"t\.\s?u\.\s?ambiente")),
    Code("cod. antimafia", "Codice delle leggi antimafia", "DECRETO LEGISLATIVO_20110906_159",
         (r"codice\s+antimafia",)),
    Code("cod. pari opportunità", "Codice delle pari opportunità", "DECRETO LEGISLATIVO_20060411_198",
         (r"codice\s+delle\s+pari\s+opportunit",)),
    Code("cod. terzo settore", "Codice del Terzo settore", "DECRETO LEGISLATIVO_20170703_117",
         (r"codice\s+del\s+terzo\s+settore",)),
    Code("c.g.c.", "Codice di giustizia contabile", "DECRETO LEGISLATIVO_20160826_174",
         (r"codice\s+di\s+giustizia\s+contabile",), "Allegato 1 Codice della giustizia contabile"),
    Code("c.p.i.", "Codice della proprietà industriale", "DECRETO LEGISLATIVO_20050210_30",
         (r"c\.\s?p\.\s?i\.", r"codice\s+della\s+propriet[àa]'?\s+industriale")),
    Code("proc. trib.", "Disposizioni sul processo tributario", "DECRETO LEGISLATIVO_19921231_546",
         (r"d\.?\s?lgs\.?\s+546/1992",)),
)


@dataclass(frozen=True)
class Extra:
    """A single act fetched article by article from the Normattiva open-data API."""

    key: str
    title: str
    urn: str
    kind: str        # the words used in generic citations: "D.Lgs.", "L.", "D.P.R.", "D.M.", "D.L."
    number: str
    year: int
    last: int        # highest article number to try
    aliases: tuple[str, ...] = ()


# The acts a litigation and advisory practice cites every week that are not codes.
EXTRAS: tuple[Extra, ...] = (
    Extra("Cost.", "Costituzione della Repubblica italiana", "urn:nir:stato:costituzione:1947-12-27",
          "Cost.", "", 1947, 139, (r"Cost\.", r"Costituzione")),
    Extra("D.Lgs. 231/2002", "Ritardi di pagamento nelle transazioni commerciali",
          "urn:nir:stato:decreto.legislativo:2002-10-09;231", "D.Lgs.", "231", 2002, 12),
    Extra("L. 247/2012", "Nuova disciplina dell'ordinamento della professione forense",
          "urn:nir:stato:legge:2012-12-31;247", "L.", "247", 2012, 67, (r"legge\s+professionale\s+forense",)),
    Extra("D.M. 55/2014", "Parametri per la liquidazione dei compensi per la professione forense",
          "urn:nir:stato:decreto:2014-03-10;55", "D.M.", "55", 2014, 29,
          (r"parametri\s+forensi",)),
    Extra("D.P.R. 115/2002", "Testo unico in materia di spese di giustizia",
          "urn:nir:stato:decreto.del.presidente.della.repubblica:2002-05-30;115", "D.P.R.", "115", 2002, 301,
          (r"t\.\s?u\.\s?spese\s+di\s+giustizia", r"testo\s+unico\s+(?:delle\s+|in\s+materia\s+di\s+)?spese\s+di\s+giustizia")),
    Extra("D.Lgs. 28/2010", "Mediazione finalizzata alla conciliazione delle controversie civili e commerciali",
          "urn:nir:stato:decreto.legislativo:2010-03-04;28", "D.Lgs.", "28", 2010, 24),
    Extra("D.L. 132/2014", "Degiurisdizionalizzazione e negoziazione assistita",
          "urn:nir:stato:decreto.legge:2014-09-12;132", "D.L.", "132", 2014, 22),
    Extra("L. 689/1981", "Modifiche al sistema penale (sanzioni amministrative)",
          "urn:nir:stato:legge:1981-11-24;689", "L.", "689", 1981, 43),
    Extra("D.Lgs. 231/2001", "Responsabilità amministrativa degli enti",
          "urn:nir:stato:decreto.legislativo:2001-06-08;231", "D.Lgs.", "231", 2001, 85),
    Extra("L. 392/1978", "Disciplina delle locazioni di immobili urbani",
          "urn:nir:stato:legge:1978-07-27;392", "L.", "392", 1978, 84, (r"legge\s+sull'equo\s+canone",)),
    Extra("L. 431/1998", "Disciplina delle locazioni e del rilascio degli immobili adibiti ad uso abitativo",
          "urn:nir:stato:legge:1998-12-09;431", "L.", "431", 1998, 14),
    Extra("L. 300/1970", "Statuto dei lavoratori", "urn:nir:stato:legge:1970-05-20;300", "L.", "300", 1970, 41,
          (r"statuto\s+dei\s+lavoratori",)),
    Extra("D.Lgs. 150/2011", "Riduzione e semplificazione dei procedimenti civili di cognizione",
          "urn:nir:stato:decreto.legislativo:2011-09-01;150", "D.Lgs.", "150", 2011, 36),
    Extra("L. 241/1990", "Procedimento amministrativo e diritto di accesso", "urn:nir:stato:legge:1990-08-07;241",
          "L.", "241", 1990, 31),
    Extra("D.Lgs. 23/2015", "Contratto di lavoro a tempo indeterminato a tutele crescenti",
          "urn:nir:stato:decreto.legislativo:2015-03-04;23", "D.Lgs.", "23", 2015, 12, (r"jobs\s+act",)),
)

# Folder name prefix -> the words used in generic citations of the code's own decree.
FOLDER_KIND = {
    "DECRETO LEGISLATIVO": "D.Lgs.",
    "REGIO DECRETO": "R.D.",
    "DECRETO DEL PRESIDENTE DELLA REPUBBLICA": "D.P.R.",
    "DECRETO": "D.M.",
    "LEGGE": "L.",
}


@dataclass(frozen=True)
class AcquisitionAct:
    """A whole-act acquisition, independent of retrieval ranking or guessed article limits."""

    key: str
    source: str
    identifier: str
    aliases: tuple[str, ...] = ()
    external_id: str = ""


ACQUISITIONS = (
    AcquisitionAct("D.P.R. 600/1973", "normattiva-export", "DECRETO DEL PRESIDENTE DELLA REPUBBLICA_19730929_600"),
    AcquisitionAct("L. 287/1990", "normattiva-export", "LEGGE_19901010_287"),
    AcquisitionAct("L. 24/2017", "normattiva-export", "LEGGE_20170308_24"),
    AcquisitionAct("L. 218/1995", "normattiva-export", "LEGGE_19950531_218"),
    AcquisitionAct("L. 203/1982", "normattiva-export", "LEGGE_19820503_203"),
    AcquisitionAct("D.Lgs. 286/1998", "normattiva-export", "DECRETO LEGISLATIVO_19980725_286"),
    AcquisitionAct("D.Lgs. 33/2013", "normattiva-export", "DECRETO LEGISLATIVO_20130314_33"),
    AcquisitionAct("D.Lgs. 385/1993", "normattiva-export", "DECRETO LEGISLATIVO_19930901_385"),
    AcquisitionAct("D.Lgs. 58/1998", "normattiva-export", "DECRETO LEGISLATIVO_19980224_58"),
    AcquisitionAct("D.Lgs. 81/2008", "normattiva-export", "DECRETO LEGISLATIVO_20080409_81"),
    AcquisitionAct("D.P.R. 309/1990", "normattiva-export", "DECRETO DEL PRESIDENTE DELLA REPUBBLICA_19901009_309"),
    AcquisitionAct("D.P.R. 380/2001", "normattiva-export", "DECRETO DEL PRESIDENTE DELLA REPUBBLICA_20010606_380"),
    AcquisitionAct("D.P.R. 917/1986", "normattiva-export", "DECRETO DEL PRESIDENTE DELLA REPUBBLICA_19861222_917"),
    AcquisitionAct("GDPR", "eu-cellar", "32016R0679",
                   (r"GDPR\b", r"regolamento\s*(?:\(UE\))?\s*2016/679"), "gdpr"),
    AcquisitionAct("AI Act", "eu-cellar", "32024R1689",
                   (r"AI\s*Act\b", r"regolamento\s*(?:\(UE\))?\s*2024/1689"), "aiact"),
    AcquisitionAct("NIS2", "eu-cellar", "32022L2555",
                   (r"NIS\s*2\b", r"direttiva\s*(?:\(UE\))?\s*2022/2555"), "nis2"),
)
