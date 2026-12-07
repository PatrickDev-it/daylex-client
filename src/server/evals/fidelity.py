"""Fidelity of what Daylex reads from a document: every figure, date, article, docket number, code and table row,
character for character, through the path a file takes in production (`fascicolo.extract`: doc_extract, the PDF text
layer, and the OCR worker's engine, page_ocr), on synthetic pages built to break it.

    python -m evals.fidelity make OUT [--seeds N]
    python -m evals.fidelity read OUT --ocr-url URL --layout-dir DIR [--upright-dir DIR] [--only NAME...]
    python -m evals.fidelity score OUT

`make` needs reportlab, pypdfium2 and Pillow; `read` the OCR worker's environment (page_ocr, Paddle) and a
llama-server holding MiniCPM-OCR; `score` only this file. Every name, number and code is invented, and the codes
carry valid check characters, so a misread one is told from a real one.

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
import json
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


def documents(seeds: int) -> list[Doc]:
    out = []
    for seed in range(seeds):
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
    from PIL import Image, ImageChops, ImageFilter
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
    raise ValueError(variant)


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


def make(out: Path, seeds: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    truth = {}
    for n, doc in enumerate(documents(seeds)):
        pdf = native_pdf(doc)
        page = render(pdf)
        files = {"native": ("pdf", pdf)}
        for variant, ext in IMAGE_VARIANTS.items():
            image = degrade(page, variant, n)
            buffer = io.BytesIO()
            image.save(buffer, "PNG" if ext == "png" else "JPEG", **({} if ext == "png" else {"quality": 92}))
            files[variant] = (ext, buffer.getvalue())
        scanned = degrade(page, "scan", n)
        files["scanpdf"] = ("pdf", image_pdf(scanned, 60))
        noisy = [scanner_noise(line, random.Random(n)) for line in doc.lines()]
        files["hybrid"] = ("pdf", image_pdf(scanned, 60, noisy))
        for variant, (ext, data) in files.items():
            (out / f"{doc.name}__{variant}.{ext}").write_bytes(data)
        truth[doc.name] = {"layout": doc.layout, "lines": doc.lines(), "rows": doc.table_rows(),
                           "keys": [[k.text, k.kind] for k in doc.key_tokens()]}
    (out / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(truth), "documents,", len(truth) * len(VARIANTS), "files in", out)


# ---------------------------------------------------------------- reading, as production reads


def read(out: Path, ocr_url: str, alias: str, layout_dir: str, upright_dir: str, only: list[str],
         parallel: int = 2) -> None:
    """Every file through `fascicolo.extract`, the scanned pages read by the worker's own engine (ocr_worker.minicpm)
    where production reaches it through its socket."""
    import os
    import tempfile

    from daylex_server import ocr_worker
    from daylex_server.casefile import fascicolo, ocr

    work = Path(tempfile.mkdtemp(prefix="fidelity-"))
    port = ocr_url.rsplit(":", 1)[1].strip("/")
    engine = ocr_worker.minicpm({"OCR_MODEL_PORT": port, "OCR_MODEL_ALIAS": alias, "OCR_LAYOUT_DIR": layout_dir,
                                 "OCR_UPRIGHT_DIR": upright_dir, "OCR_LAYOUT_DEVICE": "cpu",
                                 "OCR_MODEL_PARALLEL": str(ocr.WORKERS), "RUNTIME_DIRECTORY": str(work)})
    ocr.read_page = engine  # the worker's answer without the socket hop: same engine, same OcrResult
    os.environ["OCR_WORKER_SOCKET"] = str(work / "unused.sock")
    target = out / "read"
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


def score(out: Path) -> dict[str, Any]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from daylex_server.kit.amounts import figures_in
    from daylex_server.kit.dates import dates_in

    truth = json.loads((out / "truth.json").read_text(encoding="utf-8"))
    by_variant: dict[str, Counter] = defaultdict(Counter)
    by_kind: dict[str, Counter] = defaultdict(Counter)
    by_layout: dict[str, Counter] = defaultdict(Counter)
    altered: list[dict[str, str]] = []
    cers: dict[str, list[float]] = defaultdict(list)
    for path in sorted((out / "read").glob("*.json")):
        name, variant = path.stem.split("__")
        gt, got = truth[name], json.loads(path.read_text(encoding="utf-8"))
        text = "\n".join(got["pages"])
        flagged = any(q.get("status") in ("uncertain", "failed", "unread") for q in got["quality"]) or not text.strip()
        counts = Counter()
        for token, kind in gt["keys"]:
            verdict, wrote = token_class(token, text)
            counts[verdict] += 1
            by_kind[kind][verdict] += 1
            if verdict == "altered":
                counts["silent"] += not flagged
                altered.append({"file": path.stem, "kind": kind, "page": token, "text": wrote})
        counts["rows"] += len(gt["rows"])
        counts["rows_whole"] += sum(row_whole(r, text) for r in gt["rows"])
        truth_text = "\n".join(gt["lines"])  # a table's rows are among its lines, their cells parted by spaces
        true_amounts, true_dates = figures_in(truth_text), dates_in(truth_text)
        counts["phantom_amounts"] += len(figures_in(text) - true_amounts)
        counts["phantom_dates"] += len(dates_in(text) - true_dates)
        counts["flagged"] += flagged
        counts["files"] += 1
        cers[variant].append(page_cer(truth_text, text))
        by_variant[variant] += counts
        by_layout[gt["layout"]] += counts
    report = {"variants": {v: dict(c) | {"cer": round(sum(cers[v]) / len(cers[v]), 4)} for v, c in by_variant.items()},
              "layouts": {k: dict(c) for k, c in by_layout.items()}, "kinds": {k: dict(c) for k, c in by_kind.items()},
              "altered": altered}
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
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


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make")
    m.add_argument("out", type=Path)
    m.add_argument("--seeds", type=int, default=2)
    r = sub.add_parser("read")
    r.add_argument("out", type=Path)
    r.add_argument("--ocr-url", required=True)
    r.add_argument("--ocr-alias", default="minicpm-ocr")
    r.add_argument("--layout-dir", required=True)
    r.add_argument("--upright-dir", default="")
    r.add_argument("--only", nargs="*", default=[])
    r.add_argument("--parallel", type=int, default=2)
    s = sub.add_parser("score")
    s.add_argument("out", type=Path)
    args = p.parse_args()
    if args.command == "make":
        make(args.out, args.seeds)
    elif args.command == "read":
        read(args.out, args.ocr_url, args.ocr_alias, args.layout_dir, args.upright_dir, args.only, args.parallel)
    else:
        score(args.out)


if __name__ == "__main__":
    main()
