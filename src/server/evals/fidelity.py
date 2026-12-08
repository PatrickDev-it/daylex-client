"""Fidelity of what Daylex reads from a document: every figure, date, article, docket number, code and table row,
character for character, through the path a file takes in production (`fascicolo.extract`: doc_extract, the PDF text
layer, and the OCR worker's engine, page_ocr), on synthetic pages built to break it.

    python -m evals.fidelity make OUT [--seeds N] [--first SEED] [--hard | --extreme]
    python -m evals.fidelity read OUT --ocr-url URL --layout-dir DIR [--upright-dir DIR] [--only NAME...]
                                      [--engine minicpm|paddle-vl|http] [--into FOLDER]
    python -m evals.fidelity score OUT [--into FOLDER]
    python -m evals.fidelity compare OUT FOLDER FOLDER...
    python -m evals.fidelity long make OUT [--pages 10000] [--sets SET...] [--every 20]
    python -m evals.fidelity long read OUT --ocr-url URL --layout-dir DIR [--upright-dir DIR] [--into FOLDER]
    python -m evals.fidelity long score OUT [--into FOLDER]

`make` needs reportlab, pypdfium2 and Pillow; `read` the OCR worker's environment (page_ocr, Paddle) and a
llama-server holding MiniCPM-OCR; `score` only this file. Every name, number and code is invented, and the codes
carry valid check characters, so a misread one is told from a real one. `--hard` makes the pages that break readers
in the wild instead (`HARD_VARIANTS`): a real fax, a page scanned askew, a stamp and a signature over the words, a
phone photo at a slant with a shadow, a folded and bent letter, a faded copy, a copy of a fax; `--extreme` the rarer
ones (`EXTREME_VARIANTS`): a page upside down, a COPIA watermark, a carbon copy, coloured paper, a dot-matrix print,
pen marks, a halftone photocopy, a chat app's JPEG, a photo in dim light, the back page showing through. `--engine`
names who reads the scanned pages, to compare engines on the same pages through the same path (`engine`). `long` is
one court file of ten thousand pages, read as production reads it, the deadline and then the background (`long_make`).

What is scored, for each critical token of a page (a `Key`):
- exact: written as on the page, spacing aside;
- spacing: the same characters with a space added or lost inside ("1.250, 00"), which a parser of amounts misses;
- altered: one or two characters away (edit distance on the text without spaces): the silent misreading;
- missing: nothing near it.
A row of a table is whole when one line of the text holds all its cells in order. A page's altered tokens are silent
when the page was not marked uncertain. `phantom` amounts and dates are parsed from the text but are on no page.
"""

from __future__ import annotations

import argparse
import io
import itertools
import json
import math
import random
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from doc_extract.identifiers import cf_check, piva_check
from doc_extract.marks import superscript

MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
          "novembre", "dicembre")
FONTS = Path("/usr/share/fonts/truetype/dejavu")
FACES = {"serif": "DejaVuSerif", "serif-bold": "DejaVuSerif-Bold", "sans": "DejaVuSans", "sans-bold": "DejaVuSans-Bold",
         "mono": "DejaVuSansMono"}
VARIANTS = ("native", "clean", "scan", "fax", "photo", "lowres", "copy", "rotated", "scanpdf", "hybrid")
IMAGE_VARIANTS = {"clean": "png", "scan": "jpg", "fax": "png", "photo": "jpg", "lowres": "jpg", "copy": "png",
                  "rotated": "jpg"}
HARD_VARIANTS = {"fax204": "png", "skew": "jpg", "stamp": "jpg", "keystone": "jpg", "curl": "jpg", "faded": "png",
                 "faxcopy": "png"}
EXTREME_VARIANTS = {"upside": "jpg", "watermark": "jpg", "carbon": "jpg", "tinted": "jpg", "dotmatrix": "png",
                    "annotated": "jpg", "halftone": "png", "jpeg10": "jpg", "lowlight": "jpg", "bleed": "jpg"}


# ---------------------------------------------------------------- invented values, with valid check characters

def iban_check(country: str, bban: str) -> str:
    """The two check digits of an IBAN (ISO 13616, mod 97)."""
    digits = "".join(str(int(c, 36)) for c in bban + country + "00")
    return f"{98 - int(digits) % 97:02d}"


def codice_fiscale(rng: random.Random) -> str:
    letters = lambda n: "".join(rng.choice("BCDFGLMNPRSTVZ") for _ in range(n))
    day = rng.randint(1, 28) + rng.choice((0, 40))
    head = (letters(3) + letters(3) + f"{rng.randint(40, 99):02d}" + rng.choice("ABCDEHLMPRST") + f"{day:02d}"
            + rng.choice("ABCDEFGHLM") + f"{rng.randint(1, 999):03d}")
    return head + cf_check(head)


def partita_iva(rng: random.Random) -> str:
    head = "".join(str(rng.randint(0, 9)) for _ in range(7)) + f"{rng.randint(1, 100):03d}"
    return head + piva_check(head)


def iban(rng: random.Random) -> str:
    bban = (rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + "".join(str(rng.randint(0, 9)) for _ in range(10))
            + "".join(rng.choice("0123456789") for _ in range(12)))
    return "IT" + iban_check("IT", bban) + bban


def grouped(code: str) -> str:
    return " ".join(code[i:i + 4] for i in range(0, len(code), 4))


def euro(cents: int) -> str:
    whole, rest = divmod(abs(cents), 100)
    return ("-" if cents < 0 else "") + f"{whole:,}".replace(",", ".") + f",{rest:02d}"


def day(rng: random.Random, first: int = 2019, last: int = 2027) -> tuple[int, int, int]:
    return rng.randint(1, 28), rng.randint(1, 12), rng.randint(first, last)


def short_date(d: tuple[int, int, int]) -> str:
    return f"{d[0]:02d}/{d[1]:02d}/{d[2]}"


def long_date(d: tuple[int, int, int]) -> str:
    return f"{'1°' if d[0] == 1 else d[0]} {MONTHS[d[1] - 1]} {d[2]}"


def roman(n: int) -> str:
    return ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"][n - 1]


def article(rng: random.Random) -> str:
    """A reference to a rule as Italian legal text writes it, with every part a reader cannot afford to misread."""
    n = rng.randint(2, 2969)
    suffix = rng.choice(["", "", "", "-bis", "-ter", "-quater"])
    code = rng.choice(["c.c.", "c.p.c.", "c.p.", "c.p.p."])
    forms = [
        f"art. {n}{suffix} {code}",
        f"art. {n}, comma {rng.randint(1, 9)}, {code}",
        f"art. {rng.randint(2, 400)}, comma {rng.randint(1, 4)}, n. {rng.randint(1, 5)}, c.p.c.",
        f"artt. {n} e {n + rng.randint(1, 9)} {code}",
        f"art. {rng.randint(1, 139)}, comma {rng.randint(1, 5)}, lett. {rng.choice('abcdefgh')}), Cost.",
        f"D.Lgs. {long_date(day(rng, 1990, 2024))}, n. {rng.randint(1, 350)}",
        f"L. {long_date(day(rng, 1942, 2024))}, n. {rng.randint(1, 900)}",
        f"art. {rng.randint(1, 99)} del D.P.R. n. {rng.randint(100, 999)}/{rng.randint(1970, 2020)}",
        f"Reg. (UE) {rng.randint(2012, 2024)}/{rng.randint(100, 2999)}",
        f"Cass. civ., Sez. {roman(rng.randint(1, 6))}, {short_date(day(rng, 2010, 2026))}, n. {rng.randint(100, 39999)}",
        f"Cass., Sez. Un., n. {rng.randint(100, 39999)}/{rng.randint(2005, 2026)}",
    ]
    return rng.choice(forms)


# ---------------------------------------------------------------- documents and their truth


@dataclass(frozen=True)
class Key:
    """A token a legal reader cannot afford to lose or misread; `kind` names what it is."""
    text: str
    kind: str


@dataclass(frozen=True)
class Sup:
    """A footnote mark set as superscript right after the word or figure before it."""
    text: str


Part = str | Key | Sup


@dataclass
class Block:
    kind: str  # "title", "para", "table", "notes"
    parts: list[Part] = field(default_factory=list)
    rows: list[list[list[Part]]] = field(default_factory=list)
    header: int = 0
    spans: list[tuple[int, int, int, int]] = field(default_factory=list)  # (col0, row0, col1, row1)
    widths: list[float] = field(default_factory=list)
    grid: bool = True
    size: float = 10.5
    face: str = "serif"
    align: str = "justify"


@dataclass
class Doc:
    name: str
    layout: str
    blocks: list[Block]
    landscape: bool = False

    def key_tokens(self) -> list[Key]:
        found = [p for b in self.blocks for p in b.parts if isinstance(p, Key)]
        found += [p for b in self.blocks for row in b.rows for cell in row for p in cell if isinstance(p, Key)]
        return found

    def lines(self) -> list[str]:
        out: list[str] = []
        for b in self.blocks:
            if b.parts:
                out.append(plain(b.parts))
            out += [" ".join(plain(cell) for cell in row) for row in b.rows]
        return out

    def table_rows(self) -> list[list[str]]:
        """The data rows of every table, their non-empty cells, as the page writes them."""
        return [[plain(cell) for cell in row if plain(cell)] for b in self.blocks if b.kind == "table"
                for row in b.rows[b.header:]]


def plain(parts: list[Part]) -> str:
    return "".join(superscript(p.text) if isinstance(p, Sup) else p.text if isinstance(p, Key) else p
                   for p in parts)


def K(text: str, kind: str) -> Key:
    return Key(text, kind)


def amount(rng: random.Random, low: int, high: int) -> int:
    """Cents between `low` and `high`; one in four a round figure in euros, as a fee or a sum claimed often is."""
    cents = rng.randint(low, high)
    return cents - cents % 100 if rng.random() < .25 else cents


def atto(rng: random.Random) -> Doc:
    city = rng.choice(["ANCONA", "BERGAMO", "CATANIA", "FERRARA", "LECCE", "PERUGIA", "TREVISO", "UDINE"])
    rg = f"R.G. n. {rng.randint(100, 29999)}/{rng.randint(2019, 2026)}"
    a1, a2, a3 = (amount(rng, 10_000, 9_999_999) for _ in range(3))
    d1, d2, d3 = (day(rng) for _ in range(3))
    arts = [article(rng) for _ in range(7)]
    return Doc("atto", "atto", [
        Block("title", [f"TRIBUNALE ORDINARIO DI {city}"], size=14, face="serif-bold", align="center"),
        Block("title", [f"Sezione {roman(rng.randint(1, 6))} Civile - ", K(rg, "docket")], size=11, align="center"),
        Block("para", ["Con atto di citazione notificato il ", K(short_date(d1), "date"), " la società attrice "
                       "conveniva in giudizio la convenuta chiedendo la risoluzione del contratto ai sensi dell'",
                       K(arts[0], "ref"), " e la condanna al pagamento di € ", K(euro(a1), "amount"),
                       ", oltre interessi dal ", K(long_date(d2), "date"), " al saldo."]),
        Block("para", ["La convenuta eccepiva l'incompetenza ex ", K(arts[1], "ref"), " e, nel merito, "
                       "l'inadempimento dell'attrice per il mancato pagamento della rata di € ", K(euro(a2), "amount"),
                       ", richiamando ", K(arts[2], "ref"), " e ", K(arts[3], "ref"), "."]),
        Block("para", ["Il Giudice, all'udienza del ", K(short_date(d3), "date"), ", concedeva i termini di cui all'",
                       K(arts[4], "ref"), " e liquidava in via provvisionale € ", K(euro(a3), "amount"),
                       ". Si richiamano altresì ", K(arts[5], "ref"), " e ", K(arts[6], "ref"), "."]),
        Block("para", ["La penale contrattuale è pari allo ", K(f"{rng.randint(0, 9)},{rng.randint(1, 99):02d}%",
                                                                  "percent"),
                       " per ogni giorno di ritardo, per ", K(f"{rng.randint(11, 400)} giorni", "number"),
                       " complessivi, secondo il prospetto in atti alle ", K(f"ore {rng.randint(8, 18)}:"
                                                                             f"{rng.choice([0, 15, 30, 45]):02d}",
                                                                             "time"), "."]),
    ])


def fatture(rng: random.Random) -> Doc:
    rows, tot = [], [0, 0, 0]
    year = rng.randint(2021, 2026)
    for i in range(10):
        base = amount(rng, 5_000, 4_999_999)
        vat = round(base * .22)
        rows.append([[K(short_date((rng.randint(1, 28), i + 1, year)), "date")],
                     [K(f"FT-{year}/{rng.randint(1, 9999):04d}", "code")],
                     [rng.choice(["Fornitura materiali", "Manodopera cantiere", "Noleggio ponteggio",
                                  "Trasporto e smaltimento", "Consulenza tecnica", "Opere murarie"])],
                     [K(euro(base), "amount")], [K(euro(vat), "amount")], [K(euro(base + vat), "amount")]])
        tot = [tot[0] + base, tot[1] + vat, tot[2] + base + vat]
    rows.append([["TOTALE"], [""], [""], [K(euro(tot[0]), "amount")], [K(euro(tot[1]), "amount")],
                 [K(euro(tot[2]), "amount")]])
    head = [["Data"], ["N. fattura"], ["Descrizione"], ["Imponibile €"], ["IVA 22% €"], ["Totale €"]]
    return Doc("fatture", "fatture", [
        Block("title", ["PROSPETTO DELLE FATTURE INSOLUTE"], size=13, face="serif-bold", align="center"),
        Block("para", ["Allegato al ricorso per decreto ingiuntivo - creditore P.IVA ",
                       K(partita_iva(rng), "code")], size=10),
        Block("table", rows=[head] + rows, header=1, widths=[66, 76, 112, 78, 72, 79], size=9, face="sans",
              align="right"),
    ])


def estratto(rng: random.Random) -> Doc:
    balance = amount(rng, 100_000, 5_000_000)
    rows = []
    year = rng.randint(2022, 2026)
    for i in range(14):
        move = amount(rng, 1_000, 900_000)
        debit = rng.random() < .6
        balance += -move if debit else move
        when = (rng.randint(1, 28), (i // 2) + 1, year)
        rows.append([[K(short_date(when), "date")], [short_date((min(28, when[0] + 1), when[1], year))],
                     [rng.choice(["BONIFICO SEPA", "ADDEBITO SDD", "PAGAMENTO POS", "VERS. CONTANTI", "COMMISSIONI",
                                  "RATA MUTUO"])],
                     [K(euro(move), "amount")] if debit else [""], [""] if debit else [K(euro(move), "amount")],
                     [K(euro(balance), "amount")]])
    head = [["Data op."], ["Valuta"], ["Descrizione"], ["Dare"], ["Avere"], ["Saldo"]]
    return Doc("estratto", "estratto", [
        Block("title", ["ESTRATTO CONTO CORRENTE"], size=12, face="sans-bold", align="left"),
        Block("para", ["IBAN ", K(grouped(iban(rng)), "code"), " - periodo dal ",
                       K(short_date((1, 1, year)), "date"), " al ", K(short_date((31, 7, year)), "date")],
              size=9, face="mono", align="left"),
        Block("table", rows=[head] + rows, header=1, widths=[66, 66, 120, 76, 76, 79], grid=False, size=8.5,
              face="mono", align="right"),
    ])


def interessi(rng: random.Random) -> Doc:
    rows = []
    capital = amount(rng, 500_000, 20_000_000)
    start = (1, 1, rng.randint(2015, 2020))
    for i in range(8):
        rate = rng.choice([0.05, 0.3, 0.8, 1.25, 2.5, 3.75, 4.5, 8.0, 12.25])
        days = rng.randint(30, 365)
        interest = round(capital * rate / 100 * days / 365)
        end = (min(28, start[0] + rng.randint(0, 20)), rng.randint(1, 12), start[2] + 1)
        rows.append([[K(short_date(start), "date")], [K(short_date(end), "date")], [K(euro(capital), "amount")],
                     [K(f"{rate:.2f}%".replace(".", ","), "percent")], [K(str(days), "number")],
                     [K(euro(interest), "amount")]])
        start = (end[0], end[1], end[2])
    head = [["Periodo"], [""], ["Capitale €"], ["Interessi"], [""], [""]]
    sub = [["dal"], ["al"], [""], ["tasso"], ["giorni"], ["importo €"]]
    return Doc("interessi", "interessi", [
        Block("title", ["CALCOLO DEGLI INTERESSI LEGALI E MORATORI"], size=12, face="serif-bold", align="center"),
        Block("para", ["Calcolo ai sensi dell'", K("art. 1284, comma 4, c.c.", "ref"), " e del ",
                       K("D.Lgs. 9 ottobre 2002, n. 231", "ref"), ", sulla sorte capitale indicata."], size=10),
        Block("table", rows=[head, sub] + rows, header=2, spans=[(0, 0, 1, 0), (3, 0, 5, 0), (2, 0, 2, 1)],
              widths=[70, 70, 90, 60, 50, 80], size=9.5, face="serif", align="center"),
    ])


def anagrafica(rng: random.Random) -> Doc:
    pairs = [("Codice fiscale", codice_fiscale(rng)), ("Partita IVA", partita_iva(rng)),
             ("IBAN", iban(rng)), ("IBAN (a gruppi)", grouped(iban(rng))),
             ("CIG", "".join(rng.choice("0123456789ABCDEF") for _ in range(10))),
             ("CUP", rng.choice("ABCDEFGHIJ") + f"{rng.randint(10, 99)}" + rng.choice("ABCDEFGHIJ")
              + "".join(str(rng.randint(0, 9)) for _ in range(11))),
             ("Protocollo", f"n. {rng.randint(1, 99999):07d}/{rng.randint(2019, 2026)}"),
             ("Targa", "".join(rng.choice("ABCDEFGHJKLMNPRSTVWXYZ") for _ in range(2)) + f"{rng.randint(100, 999)}"
              + "".join(rng.choice("ABCDEFGHJKLMNPRSTVWXYZ") for _ in range(2))),
             ("Polizza", f"{rng.randint(10, 99)}/{rng.randint(100000, 999999)}/{rng.choice('ABCDEFGH')}"),
             ("Matricola", f"{rng.randint(100000, 999999)}{rng.choice('OIL')}{rng.randint(10, 99)}"),
             ("Telefono", f"0{rng.randint(10, 99)} {rng.randint(1000000, 9999999)}"),
             ("Codice fiscale (2)", codice_fiscale(rng))]
    return Doc("anagrafica", "anagrafica", [
        Block("title", ["SCHEDA ANAGRAFICA DELLA PARTE"], size=12, face="sans-bold", align="left"),
        Block("table", rows=[[[label], [K(value, "code")]] for label, value in pairs], widths=[140, 300],
              grid=rng.random() < .5, size=10.5, face=rng.choice(["sans", "serif", "mono"]), align="left"),
    ])


def note(rng: random.Random) -> Doc:
    a1, a2 = amount(rng, 10_000, 9_999_999), amount(rng, 10_000, 999_999)
    n1, n2, n3 = (rng.randint(100, 2969) for _ in range(3))
    return Doc("note", "note", [
        Block("para", ["Il compenso pattuito, pari a € ", K(euro(a1), "amount"), Sup("1"), ", è dovuto ai sensi "
                       "dell'", K(f"art. {n1} c.c.", "ref"), Sup("2"), " e non è stato corrisposto entro il ",
                       K(short_date(day(rng)), "date"), Sup("3"), "; residua un saldo di € ",
                       K(euro(a2), "amount"), Sup("4"), "."], size=11),
        Block("notes", ["¹ Importo al netto di IVA e CPA, come da preventivo del ", K(short_date(day(rng)), "date"),
                        "."], size=7, align="left"),
        Block("notes", ["² Cfr. ", K(article(rng), "ref"), " e ", K(f"art. {n2}-bis c.p.c.", "ref"), "."], size=7,
              align="left"),
        Block("notes", ["³ Termine fissato dall'", K(f"art. {n3}, comma {rng.randint(1, 6)}, c.c.", "ref"), "."],
              size=7, align="left"),
        Block("notes", ["⁴ Calcolato al ", K(short_date(day(rng)), "date"), " con interessi al tasso dello ",
                        K(f"{rng.randint(0, 9)},{rng.randint(1, 99):02d}%", "percent"), "."], size=7, align="left"),
    ])


def decreto(rng: random.Random) -> Doc:
    sorte, fees, costs = amount(rng, 100_000, 99_999_999), amount(rng, 20_000, 900_000), amount(rng, 1_000, 99_999)
    return Doc("decreto", "decreto", [
        Block("title", ["DECRETO INGIUNTIVO"], size=13, face="serif-bold", align="center"),
        Block("title", [K(f"n. {rng.randint(100, 9999)}/{rng.randint(2019, 2026)}", "docket"), " - ",
                        K(f"R.G. n. {rng.randint(100, 29999)}/{rng.randint(2019, 2026)}", "docket")], size=10.5,
              align="center"),
        Block("para", ["Visto il ricorso depositato il ", K(short_date(day(rng)), "date"), ", ritenuta la prova "
                       "scritta del credito ex ", K("art. 633, comma 1, n. 1, c.p.c.", "ref"), ", ingiunge a ",
                       "codice fiscale ", K(codice_fiscale(rng), "code"), " di pagare, entro ",
                       K("40 giorni", "number"), " dalla notifica, la somma di € ", K(euro(sorte), "amount"),
                       " oltre interessi ", K("ex D.Lgs. n. 231/2002", "ref"), " dal ",
                       K(long_date(day(rng)), "date"), " al saldo, nonché le spese della procedura liquidate in € ",
                       K(euro(fees), "amount"), " per compensi e € ", K(euro(costs), "amount"),
                       " per esborsi, oltre rimborso forfettario del ", K("15%", "percent"), ", IVA e CPA."],
              size=11),
        Block("para", ["Avverte che entro il termine indicato può essere proposta opposizione ai sensi dell'",
                       K("art. 645 c.p.c.", "ref"), " e che, in mancanza, il decreto diverrà esecutivo ex ",
                       K("art. 647 c.p.c.", "ref"), ". Pagamento su IBAN ", K(iban(rng), "code"), "."], size=11),
    ])


LAYOUTS = {"atto": atto, "fatture": fatture, "estratto": estratto, "interessi": interessi, "anagrafica": anagrafica,
           "note": note, "decreto": decreto}


def documents(seeds: int, first: int = 0) -> list[Doc]:
    out = []
    for seed in range(first, first + seeds):
        for i, (name, build) in enumerate(LAYOUTS.items()):
            doc = build(random.Random(seed * 1000 + i))
            doc.name = f"{name}-{seed}"
            out.append(doc)
    return out


# ---------------------------------------------------------------- rendering (reportlab) and degradation (Pillow)


def _markup(parts: list[Part]) -> str:
    from xml.sax.saxutils import escape
    return "".join(f"<super>{escape(p.text)}</super>" if isinstance(p, Sup) else escape(p.text if isinstance(p, Key)
                                                                                           else p) for p in parts)


def native_pdf(doc: Doc) -> bytes:
    """The document as a word processor exports it: a PDF with its own text layer."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    for face in FACES.values():
        if face not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(face, str(FONTS / f"{face}.ttf")))
    aligns = {"justify": TA_JUSTIFY, "left": TA_LEFT, "center": TA_CENTER, "right": TA_RIGHT}
    story: list[Any] = []
    for b in doc.blocks:
        style = ParagraphStyle(b.kind, fontName=FACES[b.face], fontSize=b.size, leading=b.size * 1.35,
                               alignment=aligns[b.align])
        if b.kind != "table":
            story += [Paragraph(_markup(b.parts), style), Spacer(1, b.size * (0.3 if b.kind == "notes" else 0.8))]
            continue
        cell_style = ParagraphStyle("cell", parent=style, leading=b.size * 1.2)
        bold = {"serif": "serif-bold", "sans": "sans-bold"}.get(b.face, b.face)
        head_style = ParagraphStyle("head", parent=cell_style, fontName=FACES[bold], alignment=TA_CENTER)
        data = [[Paragraph(_markup(cell), head_style if r < b.header else cell_style) for cell in row]
                for r, row in enumerate(b.rows)]
        commands = [("VALIGN", (0, 0), (-1, -1), "MIDDLE")] + [("SPAN", (c0, r0), (c1, r1)) for c0, r0, c1, r1 in b.spans]
        if b.grid:
            commands.append(("GRID", (0, 0), (-1, -1), 0.6, colors.black))
        else:
            commands.append(("LINEBELOW", (0, b.header - 1), (-1, b.header - 1), 0.6, colors.black))
        story.append(Table(data, colWidths=b.widths, style=TableStyle(commands), repeatRows=b.header))
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=56, rightMargin=56, topMargin=60, bottomMargin=60,
                      title=doc.name).build(story)
    return out.getvalue()


def render(pdf: bytes, dpi: int = 300):
    """Page 1 of a PDF as a Pillow image."""
    import pypdfium2 as pdfium
    document = pdfium.PdfDocument(pdf)
    try:
        return document[0].render(scale=dpi / 72).to_pil().convert("RGB")
    finally:
        document.close()


def _jpeg(image, quality: int):
    from PIL import Image
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return Image.open(io.BytesIO(out.getvalue())).convert("RGB")


def degrade(image, variant: str, seed: int):
    """The page as it reaches a lawyer: scanned at 200 dpi, faxed, photographed by phone, sent small, photocopied."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
    rng = random.Random(seed)
    w, h = image.size
    if variant == "clean":
        return image
    if variant in ("scan", "rotated"):
        gray = image.convert("L").resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS)
        gray = gray.rotate(rng.uniform(-1.6, 1.6), resample=Image.BICUBIC, fillcolor=255)
        gray = gray.filter(ImageFilter.GaussianBlur(0.8)).point(lambda v: int(40 + v * 0.78))
        gray = Image.blend(gray, Image.effect_noise(gray.size, 40), 0.12)
        if variant == "rotated":
            gray = gray.rotate(rng.choice([90, 270]), expand=True)
        return _jpeg(gray.convert("RGB"), 40)
    if variant == "fax":
        small = image.convert("L").resize((w // 2, h // 2), Image.BILINEAR)
        return small.point(lambda v: 255 if v > 150 else 0).convert("1").convert("RGB")
    if variant == "photo":
        j = lambda: rng.randint(40, 140)
        quad = (-j(), -j(), -j() // 2, h + j(), w + j() // 2, h + j(), w + j(), -j())
        warped = image.transform((w, h), Image.QUAD, quad, resample=Image.BICUBIC, fillcolor=(205, 200, 190))
        shade = Image.linear_gradient("L").resize((w, h)).rotate(rng.choice([30, 120, 210, 300]), fillcolor=255)
        shade = shade.point(lambda v: int(150 + v * 0.41)).convert("RGB")
        warped = ImageChops.multiply(ImageChops.multiply(warped, shade), Image.new("RGB", (w, h), (255, 245, 225)))
        return _jpeg(warped.resize((w * 3 // 5, h * 3 // 5), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.7)), 55)
    if variant == "lowres":
        return _jpeg(image.convert("L").resize((w // 2, h // 2), Image.BILINEAR).convert("RGB"), 30)
    if variant == "copy":
        gray = image.convert("L").filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.1))
        gray = gray.point(lambda v: 0 if v < 120 else 255 if v > 200 else v)
        speckle = Image.effect_noise((w, h), 90).point(lambda v: 0 if v < 12 else 255)
        gray = ImageChops.darker(gray, speckle).point(lambda v: int(25 + v * 0.85))
        return gray.convert("RGB")
    if variant == "fax204":
        return _fax(image, rng)
    if variant == "faxcopy":
        return degrade(_fax(image, rng), "copy", seed)
    if variant == "skew":  # fed askew, the lid left open on one side
        gray = image.convert("L").resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS)
        gray = gray.rotate(rng.choice([-1, 1]) * rng.uniform(3, 7), resample=Image.BICUBIC, expand=True, fillcolor=250)
        gray = ImageChops.multiply(gray, _gradient(gray.size, rng).point(lambda v: min(255, 90 + v * 12)))
        gray = gray.filter(ImageFilter.GaussianBlur(0.7)).point(lambda v: int(30 + v * 0.8))
        gray = Image.blend(gray, Image.effect_noise(gray.size, 40), 0.1)
        return _jpeg(gray.convert("RGB"), 45)
    if variant == "stamp":
        stamped = ImageChops.multiply(image, _ink(image, rng))
        return _jpeg(stamped.resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.6)), 55)
    if variant == "keystone":  # a phone held at a slant over the desk, its own shadow on a corner
        t, j = rng.uniform(.12, .2), lambda: rng.uniform(-.03, .03)
        corners = [(w * (t + j()), h * (.05 + j())), (w * (.03 + j()), h * (.97 + j() / 2)),
                   (w * (.97 + j()), h * (.97 + j() / 2)), (w * (1 - t + j()), h * (.05 + j()))]
        source = [(0, 0), (0, h), (w, h), (w, 0)]
        photo = image.transform((w, h), Image.PERSPECTIVE, _perspective(corners, source), resample=Image.BICUBIC,
                                fillcolor=(70, 62, 55))
        shadow = Image.new("L", (w, h), 255)
        x, y = rng.choice([(0, 0), (w, 0), (0, h), (w, h)])
        ImageDraw.Draw(shadow).polygon([(x, y), (abs(x - w * .55), y), (abs(x - w * .3), abs(y - h * .35)),
                                        (x, abs(y - h * .45))], fill=140)
        shade = ImageChops.multiply(shadow.filter(ImageFilter.GaussianBlur(40)),
                                    _gradient((w, h), rng).point(lambda v: int(150 + v * 0.41)))
        photo = ImageChops.multiply(photo, Image.merge("RGB", [shade] * 3))
        photo = photo.filter(ImageFilter.Kernel((5, 5), [0] * 10 + [1] * 5 + [0] * 10, 5))  # the hand moved
        return _jpeg(photo.resize((w * 11 // 20, h * 11 // 20), Image.BILINEAR), 50)
    if variant == "curl":  # a letter folded in three, opened on a desk and photographed: each panel at its own slope
        bend, slopes = rng.uniform(-.012, .012) * h, [rng.uniform(-.012, .012) for _ in range(3)]
        def warp(x: float, y: float) -> tuple[float, float]:
            panel = min(2, int(3 * y / h))
            return x, y + bend * math.sin(math.pi * x / w) + slopes[panel] * (x - w / 2)
        photo = _mesh(image, warp, (225, 220, 210))
        crease = Image.new("L", (w, h), 255)
        draw = ImageDraw.Draw(crease)
        for fold in (h // 3, 2 * h // 3):
            for k in range(-24, 24):  # the shadow under the fold, a thin light edge over it
                draw.line([(0, fold + k), (w, fold + k)], fill=255 - int((70 if k < 0 else 20) * math.exp(-(k / 9) ** 2)))
        shade = ImageChops.multiply(crease, _gradient((w, h), rng).point(lambda v: int(170 + v * 0.33)))
        photo = ImageChops.multiply(photo, Image.merge("RGB", [shade] * 3))
        return _jpeg(photo.resize((w * 3 // 5, h * 3 // 5), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.6)), 60)
    if variant == "faded":  # toner running out: every stroke thinner, lighter toward one side
        gray = image.convert("L").filter(ImageFilter.MaxFilter(3)).resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS)
        gray = ImageChops.lighter(gray, _gradient(gray.size, rng).point(lambda v: int(v * 0.45)))
        gray = Image.blend(gray.point(lambda v: int(120 + v * 0.45)), Image.effect_noise(gray.size, 30), 0.08)
        return gray.convert("RGB")
    if variant == "upside":  # fed into the scanner the wrong way up
        return degrade(image, "scan", seed).rotate(180)
    if variant == "watermark":  # COPIA across the page in grey, as a copy for the file is printed
        mark = Image.new("L", (w, h), 255)
        font = ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), w // 6)
        ImageDraw.Draw(mark).text((w // 2, h // 2), "COPIA", fill=rng.randint(150, 190), font=font, anchor="mm")
        mark = mark.rotate(rng.uniform(35, 55), resample=Image.BICUBIC, fillcolor=255)
        return degrade(ImageChops.multiply(image, Image.merge("RGB", [mark] * 3)), "scan", seed)
    if variant == "carbon":  # a carbon copy: violet strokes, swollen and smudged, on thin grey paper
        gray = image.convert("L").filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.4))
        smudge = Image.effect_noise((w, h), 70).filter(ImageFilter.GaussianBlur(6)).point(lambda v: 200 + v // 5)
        ink = ImageChops.lighter(gray, ImageChops.invert(smudge).point(lambda v: v // 2))
        colour = Image.merge("RGB", [ink.point(lambda v: int(95 + v * 0.55)), ink.point(lambda v: int(80 + v * 0.6)),
                                     ink.point(lambda v: int(150 + v * 0.38))])
        return _jpeg(colour.resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS), 50)
    if variant == "tinted":  # coloured paper, the text a little grey on it
        paper = rng.choice([(250, 235, 150), (245, 200, 210), (200, 235, 205), (205, 220, 245)])
        gray = image.convert("L").point(lambda v: int(70 + v * 0.73))
        page = ImageChops.multiply(Image.merge("RGB", [gray] * 3), Image.new("RGB", (w, h), paper))
        return _jpeg(page.resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS), 60)
    if variant == "dotmatrix":  # a nine-pin printer: every stroke a row of separate dots
        pitch = 6
        grid = image.convert("L").resize((w // pitch, h // pitch), Image.BOX).point(lambda v: 0 if v < 200 else 255)
        page = Image.new("L", (w, h), 255)
        draw = ImageDraw.Draw(page)
        pixels = grid.load()
        for y in range(grid.size[1]):
            for x in range(grid.size[0]):
                if pixels[x, y] == 0:
                    cx, cy = x * pitch + pitch // 2, y * pitch + pitch // 2
                    draw.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=rng.randint(20, 80))
        return page.resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS).convert("RGB")
    if variant == "annotated":  # read with a pen in hand: lines underlined, a tick and a circle in the margin
        layer = Image.new("RGB", (w, h), (255, 255, 255))
        draw = ImageDraw.Draw(layer)
        left, top, right, bottom = image.convert("L").point(lambda v: 255 if v < 128 else 0).getbbox() or (0, 0, w, h)
        pen = rng.choice([(25, 45, 150), (30, 30, 30), (190, 30, 40)])
        for _ in range(4):
            y, x0 = rng.randint(top, bottom), rng.randint(left, (left + right) // 2)
            draw.line([(x0 + k * 12, y + 14 + rng.uniform(-3, 3)) for k in range((right - x0) // 12)], fill=pen,
                      width=4)
        for _ in range(3):
            x, y = rng.randint(10, max(11, left - 60)), rng.randint(top, bottom)
            draw.line([(x, y), (x + 18, y + 22), (x + 52, y - 30)], fill=pen, width=5)
            draw.ellipse([x - 8, y + 60, x + 50, y + 110], outline=pen, width=4)
        return _jpeg(ImageChops.multiply(image, layer.filter(ImageFilter.GaussianBlur(0.8))).resize(
            (w * 2 // 3, h * 2 // 3), Image.LANCZOS), 60)
    if variant == "halftone":  # printed in grey, then copied in black and white: every stroke a scatter of dots
        gray = image.convert("L").filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: int(95 + v * 0.63))
        dots = gray.resize((w * 2 // 3, h * 2 // 3), Image.LANCZOS).convert("1", dither=Image.Dither.FLOYDSTEINBERG)
        return dots.convert("RGB")
    if variant == "jpeg10":  # forwarded through a chat app: small and blocky
        return _jpeg(image.resize((w * 2 // 5, h * 2 // 5), Image.BILINEAR), 10)
    if variant == "lowlight":  # photographed under a desk lamp at night: dark, flat and grainy
        dim = image.convert("L").point(lambda v: int(35 + v * 0.38))
        grain = Image.effect_noise((w, h), 50)
        dim = Image.blend(dim, grain, 0.18).filter(ImageFilter.GaussianBlur(0.9))
        warm = Image.merge("RGB", [dim, dim.point(lambda v: int(v * 0.93)), dim.point(lambda v: int(v * 0.8))])
        return _jpeg(warm.resize((w * 3 // 5, h * 3 // 5), Image.BILINEAR), 50)
    if variant == "bleed":  # thin paper printed on both sides: the back's lines show through, mirrored
        back = ImageOps.mirror(image.convert("L")).transform((w, h), Image.AFFINE, (1, 0, 0, 0, 1, rng.randint(9, 25)),
                                                             fillcolor=255)
        through = rng.uniform(.18, .26)
        back = back.point(lambda v: int(255 - (255 - v) * through)).filter(ImageFilter.GaussianBlur(1.3))
        return degrade(ImageChops.multiply(image, Image.merge("RGB", [back] * 3)), "scan", seed)
    raise ValueError(variant)


def _gradient(size: tuple[int, int], rng: random.Random):
    """Dark (0) along one side of the page, chosen at random, to white (255) along the opposite one."""
    from PIL import Image
    return Image.linear_gradient("L").rotate(rng.choice([0, 90, 180, 270])).resize(size)


def _perspective(corners: list[tuple[float, float]], source: list[tuple[float, float]]) -> tuple[float, ...]:
    """Pillow's PERSPECTIVE coefficients that draw the `source` corners where `corners` are."""
    import numpy as np
    rows, rhs = [], []
    for (X, Y), (x, y) in zip(corners, source):
        rows += [[X, Y, 1, 0, 0, 0, -X * x, -Y * x], [0, 0, 0, X, Y, 1, -X * y, -Y * y]]
        rhs += [x, y]
    return tuple(np.linalg.solve(np.array(rows, float), np.array(rhs, float)))


def _mesh(image, warp, fill, n: int = 24):
    """The page drawn through `warp`, from a point of the picture to the point of the page it shows."""
    from PIL import Image
    w, h = image.size
    cells = []
    for i in range(n):
        for k in range(n):
            x0, x1, y0, y1 = w * i // n, w * (i + 1) // n, h * k // n, h * (k + 1) // n
            cells.append(((x0, y0, x1, y1), (*warp(x0, y0), *warp(x0, y1), *warp(x1, y1), *warp(x1, y0))))
    return image.transform((w, h), Image.MESH, cells, resample=Image.BICUBIC, fillcolor=fill)


def _fax(image, rng: random.Random):
    """A page faxed in standard mode, 204 by 98 dots per inch with no grey, printed back with every line twice: the
    sender's header across the top, the streak of a speck on its sensor, a few lines the line noise lost."""
    from PIL import Image, ImageDraw, ImageFont
    w, h = image.size
    fw, fh = w * 204 // 300, h * 98 // 300
    gray = Image.blend(image.convert("L").resize((fw, fh), Image.BOX), Image.effect_noise((fw, fh), 60), 0.08)
    bits = gray.point(lambda v: 255 if v > 165 else 0)
    draw = ImageDraw.Draw(bits)
    for _ in range(fh // 300):
        y = rng.randrange(fh)
        draw.line([(0, y), (fw, y)], fill=255)
    x = rng.randrange(fw // 8, fw * 7 // 8)
    draw.line([(x, 0), (x, fh)], fill=0)
    page = bits.resize((fw, fh * 2), Image.NEAREST)
    font = ImageFont.truetype(str(FONTS / "DejaVuSansMono.ttf"), 22)
    ImageDraw.Draw(page).text((40, 14), "FAX  DA: STUDIO LEGALE ASSOCIATO  A: CANCELLERIA  PAGINA UNO", fill=0, font=font)
    return page.point(lambda v: 255 if v > 127 else 0).convert("RGB")


def _ink(page, rng: random.Random):
    """What a hand adds to a page, as a layer to multiply over it: a round office stamp in red or blue, pressed
    unevenly over the words; a signature across a line; a line gone over with a highlighter. All of it lands where the
    page has words."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
    w, h = page.size
    left, top, right, bottom = page.convert("L").point(lambda v: 255 if v < 128 else 0).getbbox() or (0, 0, w, h)
    inside = lambda: (rng.randint(left, right), rng.randint(top, bottom))
    layer = Image.new("RGB", page.size, (255, 255, 255))
    r = w // 10  # a 42 mm stamp at 300 dpi
    c = r + 10
    mark = Image.new("L", (2 * c, 2 * c), 0)
    draw = ImageDraw.Draw(mark)
    draw.ellipse([c - r, c - r, c + r, c + r], outline=255, width=7)
    draw.ellipse([c - r * .68, c - r * .68, c + r * .68, c + r * .68], outline=255, width=4)
    ring, font = "STUDIO LEGALE ASSOCIATO * COPIA CONFORME ALL'ORIGINALE * ", ImageFont.truetype(
        str(FONTS / "DejaVuSans-Bold.ttf"), r // 7)
    for i, ch in enumerate(ring):
        angle = 360 * i / len(ring)
        glyph = Image.new("L", (r // 5, r // 5), 0)
        ImageDraw.Draw(glyph).text((r // 10, r // 10), ch, fill=255, font=font, anchor="mm")
        a = math.radians(angle - 90)
        at = (int(c + r * .84 * math.cos(a) - r // 10), int(c + r * .84 * math.sin(a) - r // 10))
        mark.paste(255, at, glyph.rotate(-angle, resample=Image.BICUBIC))
    inner = ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), r // 7)
    draw.text((c, c - r // 6), "DEPOSITATO", fill=255, font=inner, anchor="mm")
    draw.text((c, c + r // 6), "IN CANCELLERIA", fill=255, font=inner, anchor="mm")
    pressed = Image.effect_noise(mark.size, 120).point(lambda v: 0 if v < 30 else 255)  # where the ink did not take
    weight = Image.linear_gradient("L").rotate(rng.uniform(0, 360)).resize(mark.size).point(lambda v: 110 + v // 2)
    mark = ImageChops.multiply(ImageChops.multiply(mark, pressed), weight).rotate(rng.uniform(-30, 30),
                                                                                  resample=Image.BICUBIC)
    ink = rng.choice([(200, 35, 45), (35, 60, 170)])
    x, y = inside()
    layer.paste(ink, (x - c, y - c), mark)
    draw = ImageDraw.Draw(layer)
    y = inside()[1]
    draw.rectangle([left, y, right, y + 48], fill=(255, 240, 120))
    x0, y0 = inside()
    x0 = min(x0, max(left, right - 720))
    stroke = [(x0 + k * 9, y0 + 45 * math.sin(k / 3.1) + 25 * math.sin(k / 1.3) + rng.uniform(-6, 6)) for k in range(80)]
    draw.line(stroke, fill=(20, 40, 140), width=6, joint="curve")
    return layer.filter(ImageFilter.GaussianBlur(1))


def scanner_noise(text: str, rng: random.Random, rate: float = .04) -> str:
    """What a scanner's own OCR writes under a page: a few digits and separators misread, as such layers do."""
    swaps = {"0": "8", "8": "0", "1": "7", "7": "1", "5": "6", "6": "5", "3": "8", ",": ".", ".": ",", "O": "0",
             "l": "1", "S": "5", "B": "8"}
    return "".join(swaps[c] if c in swaps and rng.random() < rate else c for c in text)


def image_pdf(image, quality: int, text_lines: list[str] | None = None) -> bytes:
    """A scanned page as a PDF: the picture alone, or with a text layer drawn invisible over it (render mode 3), as a
    scanner that runs its own OCR writes it."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A4)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    buffer.seek(0)
    page.drawImage(ImageReader(buffer), 0, 0, *A4)
    if text_lines:
        text = page.beginText(56, A4[1] - 70)
        text.setTextRenderMode(3)
        text.setFont("Helvetica", 9)
        for line in text_lines:
            text.textLine(line)
        page.drawText(text)
    page.showPage()
    page.save()
    return out.getvalue()


def make(out: Path, seeds: int, first: int = 0, hard: bool = False, extreme: bool = False) -> None:
    out.mkdir(parents=True, exist_ok=True)
    truth, written = {}, 0
    for n, doc in enumerate(documents(seeds, first)):
        pdf = native_pdf(doc)
        page = render(pdf)
        scans_only = hard or extreme
        files = {} if scans_only else {"native": ("pdf", pdf)}
        for variant, ext in (EXTREME_VARIANTS if extreme else HARD_VARIANTS if hard else IMAGE_VARIANTS).items():
            image = degrade(page, variant, n)
            buffer = io.BytesIO()
            image.save(buffer, "PNG" if ext == "png" else "JPEG", **({} if ext == "png" else {"quality": 92}))
            files[variant] = (ext, buffer.getvalue())
        if not scans_only:
            scanned = degrade(page, "scan", n)
            files["scanpdf"] = ("pdf", image_pdf(scanned, 60))
            noisy = [scanner_noise(line, random.Random(n)) for line in doc.lines()]
            files["hybrid"] = ("pdf", image_pdf(scanned, 60, noisy))
        for variant, (ext, data) in files.items():
            (out / f"{doc.name}__{variant}.{ext}").write_bytes(data)
        written += len(files)
        truth[doc.name] = {"layout": doc.layout, "lines": doc.lines(), "rows": doc.table_rows(),
                           "keys": [[k.text, k.kind] for k in doc.key_tokens()]}
    (out / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(truth), "documents,", written, "files in", out)


# ---------------------------------------------------------------- reading, as production reads


def engine(name: str, ocr_url: str, alias: str, layout_dir: str, upright_dir: str, work: Path):
    """Who reads a scanned page, as a function from its PNG to the worker's `OcrResult`:
    - minicpm: production's own engine (ocr_worker.minicpm: page_ocr, MiniCPM-OCR 1.0 on the llama-server at `ocr_url`),
      with the slot and the layout reader of the OCR unit (deploy/ocr.env), or those a reading set by hand names, by
      the unit's own variables (OCR_MODEL_CTX_SIZE, OCR_MODEL_PARALLEL, OCR_LAYOUT_PROVIDER, OCR_LAYOUT_DEFORM): V4's
      folder read by V3's reader measures neither;
    - paddle-vl: PaddleOCR-VL 1.6's own pipeline, its layout model in this process and each region sent to the 0.9B
      model on the llama-server at `ocr_url`;
    - http: a service at `ocr_url` answering POST /page, the PNG as body, with {"markdown": ...}: an engine that needs
      an environment of its own (TeleOCR on vLLM).
    The other engines' markdown becomes text through page_ocr's own `plain_text`, so only the reading differs."""
    import os
    import tempfile
    from queue import Queue

    from page_ocr import plain_text

    from daylex_server import ocr_worker
    from daylex_server.casefile import ocr
    from daylex_server.kit.config import read_env_file

    if name == "minicpm":
        unit = read_env_file(Path(__file__).resolve().parents[1] / "deploy" / "ocr.env")
        named = ("OCR_MODEL_CTX_SIZE", "OCR_MODEL_PARALLEL", "OCR_LAYOUT_PROVIDER", "OCR_LAYOUT_DEFORM")
        unitwide = {key: os.environ.get(key, unit.get(key, "")) for key in named}
        return ocr_worker.minicpm({"OCR_MODEL_PORT": ocr_url.rsplit(":", 1)[1].strip("/"), "OCR_MODEL_ALIAS": alias,
                                   "OCR_LAYOUT_DIR": layout_dir, "OCR_UPRIGHT_DIR": upright_dir,
                                   "OCR_LAYOUT_DEVICE": "cpu", "RUNTIME_DIRECTORY": str(work)} | unitwide)
    if name == "paddle-vl":
        from paddleocr import PaddleOCRVL
        slots: Queue[Any] = Queue()
        for _ in range(ocr.WORKERS):
            slots.put(PaddleOCRVL(pipeline_version="v1.6", vl_rec_backend="llama-cpp-server",
                                  vl_rec_server_url=f"{ocr_url}/v1", use_doc_orientation_classify=True, device="cpu",
                                  enable_mkldnn=False))  # oneDNN fails a model read from another thread, as in page_ocr
        def markdown(image: bytes) -> str:
            pipeline = slots.get()
            path = Path(tempfile.mkstemp(suffix=".png", dir=work)[1])
            try:
                path.write_bytes(image)
                return "\n\n".join(page.markdown["markdown_texts"] for page in pipeline.predict(str(path)))
            finally:
                path.unlink()
                slots.put(pipeline)
    elif name == "http":
        import httpx
        def markdown(image: bytes) -> str:
            answer = httpx.post(f"{ocr_url}/page", content=image, timeout=3 * ocr.PAGE_TIMEOUT_S)
            answer.raise_for_status()
            return answer.json()["markdown"]
    else:
        raise ValueError(name)

    def read_page(image: bytes) -> ocr.OcrResult:
        try:
            text = plain_text(markdown(image))
        except Exception as error:  # noqa: BLE001 - a page the engine did not read is a failed page, as in the worker
            print("engine error:", type(error).__name__, str(error)[:200], flush=True)
            return ocr.OcrResult(reason="engine_error")
        return ocr.OcrResult(text, "read" if text.strip() else "empty", None, len(text.split()))
    return read_page


def engine_here(ocr_url: str, alias: str, layout_dir: str, upright_dir: str, engine_name: str = "minicpm") -> None:
    """Scanned pages read by `engine` in this process, where production reaches the worker's own engine through its
    socket: the same `OcrResult`, and fascicolo's own checks around it."""
    import os
    import tempfile

    from daylex_server.casefile import ocr

    work = Path(tempfile.mkdtemp(prefix="fidelity-"))
    ocr.read_page = engine(engine_name, ocr_url, alias, layout_dir, upright_dir, work)
    os.environ["OCR_WORKER_SOCKET"] = str(work / "unused.sock")


def read(out: Path, ocr_url: str, alias: str, layout_dir: str, upright_dir: str, only: list[str],
         parallel: int = 2, engine_name: str = "minicpm", into: str = "read", socket: str = "") -> None:
    """Every file through `fascicolo.extract`, the scanned pages read by `engine` (`engine_here`), or, given the
    `socket` of a running OCR worker (daylex-ocr), sent to it as the API sends them: its queue, its pages at once and
    its unit's limits are then part of the reading."""
    import os

    from daylex_server.casefile import fascicolo

    if socket:
        os.environ["OCR_WORKER_SOCKET"] = socket
    else:
        engine_here(ocr_url, alias, layout_dir, upright_dir, engine_name)
    target = out / into
    target.mkdir(exist_ok=True)
    mimes = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg"}
    def one(path: Path) -> None:
        started = time.monotonic()
        found = fascicolo.extract(path.name, mimes[path.suffix[1:]], path.read_bytes())
        result = {"pages": found.pages, "quality": found.quality, "notes": found.notes,
                  "seconds": round(time.monotonic() - started, 1)}
        (target / f"{path.stem}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(path.stem, result["seconds"], "s", [q.get("status") for q in found.quality], flush=True)

    files = [p for p in sorted(out.glob("*__*.*")) if not only or any(o in p.stem for o in only)]
    # Files at once, as uploads arrive together; the pages still go through fascicolo's own OCR pool.
    with ThreadPoolExecutor(parallel) as pool:
        list(pool.map(one, files))


# ---------------------------------------------------------------- scoring

_FOLD = str.maketrans({"–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "«": '"', "»": '"', "\xa0": " ",
                       " ": " ", " ": " "})
_ALNUM = "0-9A-Za-zÀ-ÿ"


def normal(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_FOLD)


def token_pattern(token: str, loose: bool = False) -> re.Pattern[str]:
    """The token as text may write it: any spacing where the page has a space (`loose`: anywhere), and no letter or
    digit glued before or after it (a figure that runs on into a footnote mark is another figure)."""
    chars = [c for c in token if c != " "] if loose else list(token)
    body = "".join(r"\s*" if c == " " else re.escape(c) + (r"\s*" if loose else "") for c in chars)
    lead = f"(?<![{_ALNUM}])" if re.match(f"[{_ALNUM}]", token) else ""
    tail = f"(?![{_ALNUM}])" if re.search(f"[{_ALNUM}]$", token) else ""
    return re.compile(lead + body + tail)


def best_distance(pattern: str, text: str) -> tuple[int, int]:
    """The least edit distance between `pattern` and any stretch of `text`, and where that stretch ends (Myers' bit
    vectors, 1999: one pass over the text)."""
    m = len(pattern)
    if not m:
        return 0, 0
    full, top = (1 << m) - 1, 1 << (m - 1)
    peq: dict[str, int] = {}
    for i, c in enumerate(pattern):
        peq[c] = peq.get(c, 0) | (1 << i)
    pv, mv, score, best, where = full, 0, m, m, 0
    for j, c in enumerate(text):
        eq = peq.get(c, 0)
        xv = eq | mv
        xh = ((((eq & pv) + pv) & full) ^ pv) | eq
        ph = mv | (~(xh | pv) & full)
        mh = pv & xh
        if ph & top:
            score += 1
        elif mh & top:
            score -= 1
        ph = (ph << 1) & full
        mh = (mh << 1) & full
        pv = mh | (~(xv | ph) & full)
        mv = ph & xv
        if score < best:
            best, where = score, j + 1
    return best, where


def token_class(token: str, text: str) -> tuple[str, str]:
    """exact, spacing, altered or missing (module docstring), and for altered what the text wrote. A token found
    whole but run on into a letter or a digit is altered: "1.250,00" followed by a footnote's "1" reads 1.250,001."""
    token, text = normal(token), normal(text)
    if token_pattern(token).search(text):
        return "exact", ""
    if token_pattern(token, loose=True).search(text):
        return "spacing", ""
    bare, flat = token.replace(" ", ""), re.sub(r"\s+", "", text)
    distance, end = best_distance(bare, flat)
    allowed = 2 if len(bare) >= 8 else 1 if len(bare) >= 4 else 0
    if distance <= allowed:
        return "altered", flat[max(0, end - len(bare) - distance - 1):end + 1]
    return "missing", ""


def row_whole(cells: list[str], text: str) -> bool:
    joined = r"[^\n]*?".join(token_pattern(normal(c), loose=True).pattern for c in cells)
    return re.search(joined, normal(text)) is not None


def page_cer(truth: str, text: str) -> float:
    a, b = re.sub(r"\s+", " ", normal(truth)).strip(), re.sub(r"[|\s]+", " ", normal(text)).strip()
    import difflib
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    same = sum(block.size for block in matcher.get_matching_blocks())
    return round((max(len(a), len(b)) - same) / max(1, len(a)), 4)


def readings(folder: Path):
    """Each file read into `folder`: its document's name, its variant, the text and whether the page was marked (an
    uncertain, failed or unread page, or no text at all)."""
    for path in sorted(folder.glob("*.json")):
        name, variant = path.stem.split("__")
        got = json.loads(path.read_text(encoding="utf-8"))
        text = "\n".join(got["pages"])
        yield name, variant, text, marked([q.get("status") for q in got["quality"]], text)


def marked(statuses: list[str | None], text: str) -> bool:
    """A reading a person is told to check: a page of it uncertain, failed or unread, or no text at all."""
    return any(s in ("uncertain", "failed", "unread") for s in statuses) or not text.strip()


class Tally:
    """Readings counted against their truth (module docstring), grouped by variant, by layout and by kind of key."""

    def __init__(self) -> None:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        self.variants: dict[str, Counter] = defaultdict(Counter)
        self.layouts: dict[str, Counter] = defaultdict(Counter)
        self.kinds: dict[str, Counter] = defaultdict(Counter)
        self.altered: list[dict[str, str]] = []
        self.cers: dict[str, list[float]] = defaultdict(list)

    def add(self, gt: dict[str, Any], text: str, flagged: bool, variant: str, label: str) -> Counter:
        """One document's reading `text`, against its truth `gt`, marked uncertain or not (`flagged`); `label` names
        it among the altered keys. Its counts."""
        from daylex_server.kit.amounts import figures_in
        from daylex_server.kit.dates import dates_in

        counts = Counter()
        for token, kind in gt["keys"]:
            verdict, wrote = token_class(token, text)
            counts[verdict] += 1
            self.kinds[kind][verdict] += 1
            if verdict == "altered":
                counts["silent"] += not flagged
                self.altered.append({"file": label, "kind": kind, "page": token, "text": wrote})
        counts["rows"] += len(gt["rows"])
        counts["rows_whole"] += sum(row_whole(r, text) for r in gt["rows"])
        truth_text = "\n".join(gt["lines"])  # a table's rows are among its lines, their cells parted by spaces
        counts["phantom_amounts"] += len(figures_in(text) - figures_in(truth_text))
        counts["phantom_dates"] += len(dates_in(text) - dates_in(truth_text))
        counts["flagged"] += flagged
        counts["files"] += 1
        self.cers[variant].append(page_cer(truth_text, text))
        self.variants[variant] += counts
        self.layouts[gt["layout"]] += counts
        return counts

    def report(self) -> dict[str, Any]:
        cer = {v: round(sum(c) / len(c), 4) for v, c in self.cers.items()}
        return {"variants": {v: dict(c) | {"cer": cer[v]} for v, c in self.variants.items()},
                "layouts": {k: dict(c) for k, c in self.layouts.items()},
                "kinds": {k: dict(c) for k, c in self.kinds.items()}, "altered": self.altered}


def score(out: Path, into: str = "read") -> dict[str, Any]:
    truth = json.loads((out / "truth.json").read_text(encoding="utf-8"))
    tally = Tally()
    for name, variant, text, flagged in readings(out / into):
        tally.add(truth[name], text, flagged, variant, f"{name}__{variant}")
    report = tally.report()
    name = "report.json" if into == "read" else f"report-{into}.json"
    (out / name).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    _print(report)
    return report


def _print(report: dict[str, Any]) -> None:
    def row(label: str, c: dict[str, int], extra: str = "") -> str:
        keys = sum(c.get(k, 0) for k in ("exact", "spacing", "altered", "missing"))
        pct = lambda k: f"{100 * c.get(k, 0) / keys:6.2f}" if keys else "     -"
        rows = f"{c.get('rows_whole', 0):>4}/{c.get('rows', 0):<4}" if c.get("rows") else "     -   "
        return (f"{label:12} {keys:>5} {pct('exact')} {pct('spacing')} {pct('altered')} {pct('missing')} "
                f"{c.get('silent', 0):>6} {rows} {c.get('phantom_amounts', 0):>5} {c.get('phantom_dates', 0):>5} "
                f"{c.get('flagged', 0):>4}/{c.get('files', 0):<4}{extra}")
    head = (f"{'':12} {'keys':>5} {'exact':>6} {'space':>6} {'alter':>6} {'miss':>6} {'silent':>6} {'rows':>9} "
            f"{'ph€':>5} {'phDt':>5} {'flag':>9}")
    for title, group in (("variant", "variants"), ("layout", "layouts"), ("kind", "kinds")):
        print(f"\n{title}\n{head}" + ("   CER" if group == "variants" else ""))
        for label, c in sorted(report[group].items()):
            print(row(label, c, f" {c['cer']:.4f}" if "cer" in c else ""))
    print("\naltered, by kind:", Counter(a["kind"] for a in report["altered"]).most_common())
    for a in report["altered"][:40]:
        print(f"  {a['file']:28} {a['kind']:8} {a['page']!r:40} -> {a['text']!r}")


def compare(out: Path, folders: list[str]) -> None:
    """Engines side by side on the same pages, from each folder's readings: per variant the keys read exactly, altered
    (silent: on a page not marked uncertain) and missing, and the whole rows; then each engine against the first, key
    by key: how many one read exactly and the other did not, with the exact McNemar p."""
    truth = json.loads((out / "truth.json").read_text(encoding="utf-8"))
    exact: dict[str, dict[tuple[str, str, int], bool]] = {}
    table: dict[str, dict[str, Counter]] = {}
    for folder in folders:
        exact[folder], table[folder] = {}, defaultdict(Counter)
        for name, variant, text, flagged in readings(out / folder):
            counts = table[folder][variant]
            for i, (token, _) in enumerate(truth[name]["keys"]):
                verdict = token_class(token, text)[0]
                counts[verdict] += 1
                counts["silent"] += verdict == "altered" and not flagged
                exact[folder][(name, variant, i)] = verdict == "exact"
            counts["rows"] += len(truth[name]["rows"])
            counts["rows_whole"] += sum(row_whole(r, text) for r in truth[name]["rows"])
    variants = sorted({v for t in table.values() for v in t})
    print(f"{'':10}" + "".join(f"{f[:28]:>30}" for f in folders))
    print(f"{'':10}" + f" {'exact':>8} {'alt(sil)':>9} {'miss':>4} {'rows':>5}" * len(folders))
    for variant in [*variants, "all"]:
        line = f"{variant:10}"
        for folder in folders:
            c = sum(table[folder].values(), Counter()) if variant == "all" else table[folder][variant]
            keys = sum(c[k] for k in ("exact", "spacing", "altered", "missing")) or 1
            line += (f" {100 * c['exact'] / keys:>8.2f} {c['altered']:>4}({c['silent']:>3}) {c['missing']:>4} "
                     f"{100 * c['rows_whole'] / max(1, c['rows']):>4.0f}%")
        print(line)
    first = folders[0]
    for other in folders[1:]:
        shared = exact[first].keys() & exact[other].keys()
        b = sum(exact[first][k] and not exact[other][k] for k in shared)
        c = sum(exact[other][k] and not exact[first][k] for k in shared)
        n = b + c
        p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n) if n else 1.0
        print(f"\n{first} only: {b}   {other} only: {c}   of {len(shared)} keys   McNemar p={p:.2g}")


# ---------------------------------------------------------------- a court file of thousands of pages

LONG_ODD = ("blank", "turned", "tiny", "huge", "hybrid")
LONG_SIZES = {"tiny": (297.64, 419.53), "huge": (2383.94, 3370.39)}  # A6, A0
A4 = (595.28, 841.89)
LONG_SESSION = "long"


def picture_page(pdf, size: tuple[float, float], image=None, jpeg: bytes | None = None, turned: bool = False) -> None:
    """A page of `size` points added to `pdf` with one picture on it, whole and in its proportions, as a scanner's PDF
    holds a sheet: `jpeg`'s bytes as they are, or a Pillow `image`; `turned`, the picture saved sideways on a landscape
    page that /Rotate 90 shows upright, as a sheet fed on its long side."""
    import pypdfium2 as pdfium
    from PIL import Image

    if turned:
        image, jpeg = (image or Image.open(io.BytesIO(jpeg))).rotate(90, expand=True), None
    width, height = (size[1], size[0]) if turned else size
    page = pdf.new_page(width, height)
    picture = pdfium.PdfImage.new(pdf)
    if jpeg is not None:
        pixels = Image.open(io.BytesIO(jpeg)).size
        picture.load_jpeg(io.BytesIO(jpeg), inline=False)
    else:
        pixels = image.size
        picture.set_bitmap(pdfium.PdfBitmap.from_pil(image.convert("L" if image.mode in ("1", "L") else "RGB")))
    fit = min(width / pixels[0], height / pixels[1])
    w, h = pixels[0] * fit, pixels[1] * fit
    picture.set_matrix(pdfium.PdfMatrix().scale(w, h).translate((width - w) / 2, (height - h) / 2))
    page.insert_obj(picture)
    page.gen_content()
    if turned:
        page.set_rotation(90)
    page.close()


def long_make(out: Path, pages: int, sets: list[Path], every: int = 20, first: int = 1000) -> None:
    """OUT/long.pdf, a court file of `pages` pages and more: the generator's documents with their text layer, and among
    them, about one page in `every`, a scanned file of `sets` (each once, the bytes of a JPEG kept) or, a time in three
    or when those run out, the next odd page (`LONG_ODD`, in turn): a blank sheet, a scan saved sideways that /Rotate
    shows upright, a receipt-sized page, an A0 sheet, a scan with a scanner's own noisy text layer. OUT/long.json holds
    each document's truth with the pages it spans."""
    import pypdfium2 as pdfium
    from PIL import Image

    rng = random.Random(pages)
    scans = []
    for folder in sets:
        truth = json.loads((folder / "truth.json").read_text(encoding="utf-8"))
        scans += [(folder, path, truth[path.stem.split("__")[0]])
                  for path in sorted(folder.glob("*__*.*")) if path.suffix in (".png", ".jpg")]
    rng.shuffle(scans)
    seeds, odd = iter(range(first, first + pages)), itertools.cycle(LONG_ODD)
    queue: list[Doc] = []
    pdf, units = pdfium.PdfDocument.new(), []
    while len(pdf) < pages:
        if not queue:
            queue = documents(1, next(seeds))
        doc, at = queue.pop(0), len(pdf) + 1
        gt = {"layout": doc.layout, "lines": doc.lines(), "rows": doc.table_rows(),
              "keys": [[k.text, k.kind] for k in doc.key_tokens()]}
        kind, variant, source = "native", "native", ""
        if rng.random() < 1 / every:
            kind = "scan" if scans and rng.random() < 2 / 3 else next(odd)
        if kind == "native":
            part = pdfium.PdfDocument(native_pdf(doc))
            pdf.import_pages(part)
            part.close()
        elif kind == "scan":
            folder, path, gt = scans.pop()
            variant, source = path.stem.split("__")[1], str(path.resolve())
            if path.suffix == ".jpg":
                picture_page(pdf, A4, jpeg=path.read_bytes())
            else:
                picture_page(pdf, A4, Image.open(path))
        elif kind == "blank":
            pdf.new_page(*A4).close()
            gt = {"layout": "blank", "lines": [], "rows": [], "keys": []}
        else:
            scanned = degrade(render(native_pdf(doc)), "scan", at)
            if kind == "hybrid":
                part = pdfium.PdfDocument(image_pdf(scanned, 60, [scanner_noise(line, random.Random(at))
                                                                  for line in doc.lines()]))
                pdf.import_pages(part)
                part.close()
            else:
                picture_page(pdf, LONG_SIZES.get(kind, A4), scanned, turned=kind == "turned")
        units.append({"first": at, "last": len(pdf), "kind": kind, "variant": variant if kind == "scan" else kind,
                      "source": source, "name": Path(source).stem if source else doc.name} | gt)
    pdf.save(str(out / "long.pdf"))
    pdf.close()
    (out / "long.json").write_text(json.dumps(units, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(units), "documents,", units[-1]["last"], "pages,", Counter(u["variant"] for u in units).most_common(),
          "in", out / "long.pdf")


def long_read(out: Path, into: str = "long-read") -> None:
    """OUT/long.pdf into a case file of its own under OUT/INTO, as production reads one: attached (`Store.add_file`,
    the scanned pages read until the OCR deadline), then the background's batches (`Store.continue_ocr`) until none
    is left; run again, it goes on from where a stopped run left. Then each page's text and status, and the times."""
    import resource
    import shutil

    from daylex_server.casefile import fascicolo

    target = out / into
    target.mkdir(exist_ok=True)
    store = fascicolo.Store(str(target / "store"))
    times = json.loads((target / "times.json").read_text()) if (target / "times.json").exists() else {}
    if not store.cards(LONG_SESSION):
        started = time.monotonic()
        part = target / "long.part"
        shutil.copyfile(out / "long.pdf", part)
        store.add_file(LONG_SESSION, "long.pdf", "application/pdf", part)
        times["attach"] = round(time.monotonic() - started, 1)
        print("attached in", times["attach"], "s", flush=True)
    started, batches = time.monotonic(), 0
    for sha in store.pending_ocr(LONG_SESSION):
        while True:
            more = store.continue_ocr(LONG_SESSION, sha)
            batches += 1
            print(f"batch {batches} {time.monotonic() - started:.0f} s", flush=True)
            if not more:
                break
    times["background"] = round(times.get("background", 0) + time.monotonic() - started, 1)
    times["batches"] = times.get("batches", 0) + batches
    times["max_rss_mb"] = max(times.get("max_rss_mb", 0), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
    (target / "times.json").write_text(json.dumps(times))
    card = store.cards(LONG_SESSION)[0]
    held = {q["page"]: q for q in card["coverage"]["pages"]}
    texts = [store.source(LONG_SESSION, "long.pdf", n)["text"] for n in range(1, card["pages"] + 1)]
    pending = store.pending_ocr(LONG_SESSION)
    status = {n: q.get("status") for n, q in held.items()}
    (target / "long.json").write_text(json.dumps({
        "pages": texts, "status": [status.get(n) for n in range(1, len(texts) + 1)],
        "method": [held.get(n, {}).get("method") for n in range(1, len(texts) + 1)], "pending": bool(pending),
        "notes": card["notes"], "times": times}, ensure_ascii=False))
    print(len(texts), "pages,", Counter(status.values()).most_common(), "pending" if pending else "", times)


def long_score(out: Path, into: str = "long-read") -> dict[str, Any]:
    """Each document of OUT/long.pdf against its truth, from the pages it spans, by kind of page (the scans by their
    variant); each scan also as its set read it alone (SET/read), to tell what the long file costs a page; blank
    sheets that came back with text; whether the card's notes say the counts its coverage holds (rfc/069: a reading
    since 08-12 keeps each page's method); and the times."""
    from daylex_server.casefile import fascicolo

    units = json.loads((out / "long.json").read_text(encoding="utf-8"))
    got = json.loads((out / into / "long.json").read_text(encoding="utf-8"))
    tally, alone, within = Tally(), Tally(), Tally()
    blank_text = 0
    for u in units:
        pages = range(u["first"] - 1, u["last"])
        text = "\n".join(got["pages"][i] for i in pages)
        flagged = marked([got["status"][i] for i in pages], text)
        if u["kind"] == "blank":
            blank_text += bool(text.strip())
            continue
        tally.add(u, text, flagged, u["variant"], f"{u['name']}@{u['first']}")
        own = Path(u["source"]).parent / "read" / f"{Path(u['source']).stem}.json" if u["source"] else None
        if own and own.exists():
            reading = json.loads(own.read_text(encoding="utf-8"))
            alone_text = "\n".join(reading["pages"])
            alone.add(u, alone_text, marked([q.get("status") for q in reading["quality"]], alone_text), "scans", "")
            within.add(u, text, flagged, "scans", "")
    coverage = [{"page": n, "method": m, "status": s}
                for n, (m, s) in enumerate(zip(got.get("method", []), got["status"], strict=False), 1)]
    report = tally.report() | {"blank_with_text": blank_text, "blank": sum(u["kind"] == "blank" for u in units),
                               "pending": got["pending"], "times": got["times"], "notes": got["notes"],
                               "notes_match_coverage": fascicolo._ocr_notes(got["notes"], coverage) == got["notes"]
                               if coverage else None}
    (out / f"report-{into}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    _print(report)
    for title, t in (("read alone", alone), ("in the long file", within)):
        c = t.variants.get("scans", Counter())
        keys = sum(c[k] for k in ("exact", "spacing", "altered", "missing"))
        print(f"scans {title:17} keys {keys:>5}  exact {100 * c['exact'] / max(1, keys):6.2f}  altered "
              f"{c['altered']:>4}  missing {c['missing']:>4}" if keys else f"scans {title:17} none read alone")
    print(f"blank sheets with text: {blank_text}/{report['blank']}   pages still pending: {got['pending']}")
    print("times:", got["times"], "\nnotes:", got["notes"], "\nnotes match the coverage:",
          report["notes_match_coverage"])
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make")
    m.add_argument("out", type=Path)
    m.add_argument("--seeds", type=int, default=2)
    m.add_argument("--first", type=int, default=0, help="the first seed: documents no reading was tuned on")
    m.add_argument("--hard", action="store_true", help="HARD_VARIANTS instead of the everyday ones")
    m.add_argument("--extreme", action="store_true", help="EXTREME_VARIANTS instead of the everyday ones")
    r = sub.add_parser("read")
    r.add_argument("out", type=Path)
    r.add_argument("--only", nargs="*", default=[])
    r.add_argument("--parallel", type=int, default=2)
    r.add_argument("--socket", default="", help="a running OCR worker's socket: the pages go through it, not this "
                                                 "process (--ocr-url and --layout-dir are then the worker's)")
    s = sub.add_parser("score")
    s.add_argument("out", type=Path)
    for command in (r, s):
        command.add_argument("--into", default="read", help="the folder under OUT that holds one engine's readings")
    c = sub.add_parser("compare")
    c.add_argument("out", type=Path)
    c.add_argument("folders", nargs="+", help="folders under OUT, one per engine; the first is the reference")
    g = sub.add_parser("long")
    g.add_argument("step", choices=("make", "read", "score"))
    g.add_argument("out", type=Path)
    g.add_argument("--pages", type=int, default=10_000)
    g.add_argument("--sets", type=Path, nargs="*", default=[], help="sets whose scanned files go into the long file")
    g.add_argument("--every", type=int, default=20, help="about one page in EVERY is a scan or an odd page")
    g.add_argument("--into", default="long-read")
    for command in (r, g):
        command.add_argument("--ocr-url", required=command is g)
        command.add_argument("--ocr-alias", default="minicpm-ocr")
        command.add_argument("--layout-dir", required=command is g)
        command.add_argument("--upright-dir", default="")
        command.add_argument("--engine", default="minicpm", choices=("minicpm", "paddle-vl", "http"))
    args = p.parse_args()
    if args.command == "read" and not args.socket and not (args.ocr_url and args.layout_dir):
        p.error("read needs --socket, or --ocr-url and --layout-dir")
    if args.command == "make":
        make(args.out, args.seeds, args.first, args.hard, args.extreme)
    elif args.command == "read":
        read(args.out, args.ocr_url, args.ocr_alias, args.layout_dir, args.upright_dir, args.only, args.parallel,
             args.engine, args.into, args.socket)
    elif args.command == "compare":
        compare(args.out, args.folders)
    elif args.command == "long" and args.step == "make":
        args.out.mkdir(parents=True, exist_ok=True)
        long_make(args.out, args.pages, args.sets, args.every)
    elif args.command == "long" and args.step == "read":
        engine_here(args.ocr_url, args.ocr_alias, args.layout_dir, args.upright_dir, args.engine)
        long_read(args.out, args.into)
    elif args.command == "long":
        long_score(args.out, args.into)
    else:
        score(args.out, args.into)


if __name__ == "__main__":
    main()
