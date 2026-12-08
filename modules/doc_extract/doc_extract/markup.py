"""HTML and XML as the text a person would read. HTML is scanned by hand: the standard parser backtracks on unclosed
comments and tags until a file of a few hundred kilobytes takes minutes, and these files come from strangers. XML is
read through `guard`'s limits. An Italian electronic invoice (FatturaPA) is told as an invoice, in the Italian terms
and number format of its own specification: they name what the schema names, and have no faithful translation; the
amounts follow the currency the invoice declares (the euro sign for euros, the ISO code for any other), and the words
for what the specification adds (a discount, the stamp duty, a delivery note) and the notes about the invoice follow
the locale. What a page hides (`hidden`, `display: none`) is kept between the hidden marks."""

from __future__ import annotations

import base64
import binascii
import html
import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import NamedTuple
from xml.etree import ElementTree as ET

from . import guard
from .guard import Budget, local
from .locales import Locale
from .marks import hidden

_BLOCK = frozenset(["address", "article", "aside", "blockquote", "br", "caption", "dd", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "title", "tr", "ul"])
_HIDDEN = frozenset(["script", "style", "head", "template", "noscript", "svg"])
_NAME = re.compile(r"(/?)([A-Za-z][A-Za-z0-9:-]*)")
_ENDS = {name: re.compile(rf"</{name}\b", re.IGNORECASE) for name in _HIDDEN}
_ENDS["head"] = re.compile(r"</head\b|<body\b", re.IGNORECASE)
_SPACES = re.compile(r"\s+")
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # characters a person never sees (a program's own "\x01")
_ATTRIBUTE = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")
_DISPLAY_NONE = re.compile(r"display\s*:\s*none", re.IGNORECASE)
# Elements with no content or no end tag to wait for, and the ones whose end tag a page may leave out.
_EMPTY = frozenset(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
                    "wbr", *_HIDDEN])
_IMPLIED = frozenset(["p", "li", "td", "th", "tr", "dt", "dd", "option", "thead", "tbody", "tfoot"])
_DEPTH = 4096  # elements tracked open at once: a page nested deeper than that is not one a person wrote


class Html(NamedTuple):
    text: str
    hidden: bool  # text the page hides was kept, between the hidden marks
    images: bool  # the page has pictures, which are not transcribed


def _veiled(tag: str) -> bool:
    """Whether the attributes of an opening tag hide its element: `hidden`, or a style of `display: none`."""
    for name, quoted, single, bare in _ATTRIBUTE.findall(tag):
        if name.lower() == "hidden":
            return True
        if name.lower() == "style" and _DISPLAY_NONE.search(quoted or single or bare):
            return True
    return False


def html_read(source: str, loc: Locale) -> Html:
    """Readable text of an HTML page: no scripts or styles, a line for each block, cells joined by " | ", entities
    decoded; what the page hides (the `hidden` attribute, `display: none`) is kept between the hidden marks, as the
    locale writes them. Every step moves forward over text it has not seen, so no input costs more than its length."""
    out: list[str] = []
    i, n, gt, pre = 0, len(source), -1, 0
    open_: list[tuple[str, bool]] = []  # the elements open, each with whether it hides its content
    open_names: dict[str, int] = {}  # how many of each are open: a closing tag with none open is ignored
    veils, veil_from, kept, images = 0, 0, False, False  # hidden elements open, where the outermost began in `out`

    def put(piece: str) -> None:
        if piece:
            out.append(piece)

    def line_has_text() -> bool:
        return bool(out) and not out[-1].endswith("\n")

    def close(name: str) -> None:
        """Closes the element `name` and whatever is open inside it; the outermost hidden one ends the marks."""
        nonlocal veils, kept
        while open_:
            last, veiled = open_.pop()
            open_names[last] -= 1
            if veiled:
                veils -= 1
                if not veils and (inner := "".join(out[veil_from:])).strip():
                    del out[veil_from:]
                    out.append(hidden(inner, loc))
                    kept = True
            if last == name:
                return

    while i < n:
        j = source.find("<", i)
        j = n if j < 0 else j
        if j > i:
            chunk = _CONTROLS.sub("", html.unescape(source[i:j]))
            if not pre:
                chunk = _SPACES.sub(" ", chunk)
                chunk = chunk.lstrip(" ") if not line_has_text() or out[-1].endswith(" ") else chunk
            put(chunk)
        if j >= n:
            break
        if source.startswith("<!--", j):
            end = source.find("-->", j + 4)
            if end < 0:
                break
            i = end + 3
            continue
        if gt < j:
            gt = source.find(">", j)
            if gt < 0:
                put(_CONTROLS.sub("", html.unescape(source[j:])))
                break
        found = _NAME.match(source, j + 1, gt) if gt - j <= guard.limits().max_tag_chars else None
        if found is None:
            if source.startswith(("<!", "<?"), j) and gt - j <= guard.limits().max_tag_chars:
                i = gt + 1
            else:
                put("<")
                i = j + 1
            continue
        closing, name = bool(found[1]), found[2].lower()
        i = gt + 1
        if closing and open_names.get(name):
            close(name)  # before the line break a block's end writes: the break is not hidden text
        if name in _HIDDEN and not closing and not source[j:gt].endswith("/"):
            end = _ENDS[name].search(source, i)
            if end is None:
                break
            i = end.start()
        elif name == "pre":
            pre = max(0, pre + (-1 if closing else 1))
        elif name in ("td", "th") and not closing and line_has_text():
            put(" | ")
        elif name == "li" and not closing:
            put("\n- " if line_has_text() else "- ")
        elif name in _BLOCK:
            put("\n")
        images = images or (not closing and name in ("img", "svg"))
        if not closing and name not in _EMPTY and not source[j:gt].endswith("/") and len(open_) < _DEPTH:
            if name in _IMPLIED and open_ and open_[-1][0] == name:
                close(name)  # `<p>a<p>b`: the second one ends the first
            veiled = _veiled(source[found.end():gt])
            open_.append((name, veiled))
            open_names[name] = open_names.get(name, 0) + 1
            if veiled:
                veil_from = len(out) if not veils else veil_from
                veils += 1
    close("")  # what the page left open
    lines = [line.strip() for line in "".join(out).split("\n")]
    text = "\n".join(line for k, line in enumerate(lines) if line or (k and lines[k - 1])).strip()
    return Html(text, kept, images)


def html_text(source: str, loc: Locale) -> str:
    """The text `html_read` gives for a page."""
    return html_read(source, loc).text


def xml_text(root: ET.Element, loc: Locale) -> tuple[str, list[str], bool]:
    """Every element that has text or attributes on a line, with its path: "Fattura/Numero: 12"."""
    budget = Budget()
    lines: list[str] = []
    stack = [(root, local(root.tag))]
    while stack and not budget.cut:
        element, path = stack.pop()
        bits = [element.text or "", *(child.tail or "" for child in element)]
        text = " ".join(" ".join(bits).split())
        if len(text) > 2000 and " " not in text[:200]:
            text = loc.say("binary_data", count=len(text))
        attrs = ", ".join(f"{local(k)}={v}" for k, v in element.attrib.items() if not local(k).startswith(("xmlns", "schema")))
        line = f"{path}: {text}" if text else path if attrs else ""
        if line and attrs:
            line += f" ({attrs})"
        if line and budget.take(line):
            lines.append(line)
        stack.extend((child, f"{path}/{local(child.tag)}") for child in reversed(element))
    notes = [loc.say("xml_cut")] if budget.cut else []
    return "\n".join(lines), notes, not budget.cut


# ---- FatturaPA -----------------------------------------------------------------------------------------------------

_DOCUMENT = {"TD01": "fattura", "TD02": "acconto/anticipo su fattura", "TD03": "acconto/anticipo su parcella",
             "TD04": "nota di credito", "TD05": "nota di debito", "TD06": "parcella", "TD24": "fattura differita"}
_PAYMENT = {"MP01": "contanti", "MP02": "assegno", "MP05": "bonifico", "MP08": "carta di pagamento", "MP12": "RIBA",
            "MP19": "SEPA direct debit", "MP23": "PagoPA"}
_TERMS = {"TP01": "a rate", "TP02": "pagamento completo", "TP03": "anticipo"}


def _kids(element: ET.Element | None, name: str) -> list[ET.Element]:
    return [c for c in element if local(c.tag) == name] if element is not None else []


def _kid(element: ET.Element | None, *path: str) -> ET.Element | None:
    for name in path:
        element = next(iter(_kids(element, name)), None)
    return element


def _val(element: ET.Element | None, *path: str) -> str:
    found = _kid(element, *path)
    return " ".join((found.text or "").split()) if found is not None else ""


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text.strip())
    except InvalidOperation:
        return None


def _money(text: str, currency: str = "EUR") -> str:
    """1234.5 -> "1.234,50 €"; a price of more decimals keeps them. Any other currency follows the amount as its ISO
    code ("1.234,50 USD"): the euro sign says euros and nothing else."""
    if (value := _decimal(text)) is None:
        return text
    cents = value.quantize(Decimal("0.01"))
    shown = format(cents if value == cents else value.normalize(), ",f").translate({ord(","): ".", ord("."): ","})
    return f"{shown} {'€' if currency == 'EUR' else currency}"


def _plain(text: str) -> str:
    """A quantity or a rate: 10.00000000 -> "10", 1.5 -> "1,50", 2.125 -> "2,125": never fewer decimals than it has."""
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return text
    if value == value.to_integral():
        shown = format(value.normalize(), "f")
    else:
        exact = value.normalize()
        shown = format(exact if exact.as_tuple().exponent < -2 else value.quantize(Decimal("0.01")), "f")
    return shown.replace(".", ",")


def _positive(text: str) -> bool:
    try:
        return Decimal(text.strip() or 0) > 0
    except InvalidOperation:
        return False


def _date(text: str) -> str:
    return re.sub(r"^(\d{4})-(\d\d)-(\d\d).*$", r"\3/\2/\1", text)


def _party(party: ET.Element | None) -> str:
    anag = _kid(party, "DatiAnagrafici")
    name = _val(anag, "Anagrafica", "Denominazione") or " ".join(
        b for b in (_val(anag, "Anagrafica", "Nome"), _val(anag, "Anagrafica", "Cognome")) if b)
    vat = _val(anag, "IdFiscaleIVA", "IdPaese") + _val(anag, "IdFiscaleIVA", "IdCodice")
    seat = _kid(party, "Sede")
    place = " ".join(b for b in (_val(seat, "CAP"), _val(seat, "Comune"),
                                 f"({_val(seat, 'Provincia')})" if _val(seat, "Provincia") else "") if b)
    street = " ".join(b for b in (_val(seat, "Indirizzo"), _val(seat, "NumeroCivico")) if b)
    bits = [name, f"P.IVA {vat}" if vat else "", f"C.F. {_val(anag, 'CodiceFiscale')}" if _val(anag, "CodiceFiscale") else "",
            ", ".join(b for b in (street, place) if b)]
    return ", ".join(b for b in bits if b)


def _adjustments(parent: ET.Element | None, money: Callable[[str], str], loc: Locale) -> list[str]:
    """The discounts and surcharges (ScontoMaggiorazione) of a line or of the document: "Sconto 10%", "Maggiorazione
    5,00 €"; the wording is the locale's."""
    found = []
    for item in _kids(parent, "ScontoMaggiorazione"):
        label = loc.say("invoice_surcharge") if _val(item, "Tipo") == "MG" else loc.say("invoice_discount")
        bits = [f"{_plain(_val(item, 'Percentuale'))}%" if _val(item, "Percentuale") else "",
                money(_val(item, "Importo")) if _val(item, "Importo") else ""]
        found.append(" ".join([label, ", ".join(b for b in bits if b)]).strip())
    return found


def _declared(general: ET.Element | None, summaries: list[ET.Element], money: Callable[[str], str],
              loc: Locale) -> list[str]:
    """A note when the amounts of the invoice do not add up to its declared total. They are the taxable amounts and
    the tax of each summary (discounts, surcharges and the cash fund are in them), the rounding, and the stamp
    duty when the total counts it; a cent of difference is rounding."""
    declared = _decimal(_val(general, "ImportoTotaleDocumento"))
    sums = [(_decimal(_val(s, "ImponibileImporto")), _decimal(_val(s, "Imposta")), _decimal(_val(s, "Arrotondamento")))
            for s in summaries]
    if declared is None or not sums or any(base is None or tax is None for base, tax, _ in sums):
        return []
    added = sum(((base or 0) + (tax or 0) + (rounded or 0) for base, tax, rounded in sums), Decimal(0))
    added += _decimal(_val(general, "Arrotondamento")) or 0
    stamp = _decimal(_val(general, "DatiBollo", "ImportoBollo")) or Decimal(0)
    if any(abs(declared - (added + extra)) <= Decimal("0.01") for extra in (Decimal(0), stamp)):
        return []
    return [loc.say("invoice_total_mismatch", computed=money(str(added)), declared=money(str(declared)))]


def _body(body: ET.Element, loc: Locale) -> tuple[list[str], list[str]]:
    """An invoice's body as lines, and the notes about it: the amounts are in the currency the invoice declares."""
    general = _kid(body, "DatiGenerali", "DatiGeneraliDocumento")
    kind, currency = _val(general, "TipoDocumento"), _val(general, "Divisa") or "EUR"

    def money(text: str) -> str:
        return _money(text, currency)

    lines = [(f"Documento {kind}{f' ({_DOCUMENT[kind]})' if kind in _DOCUMENT else ''} n. {_val(general, 'Numero')} del "
              f"{_date(_val(general, 'Data'))}, divisa {currency}")]
    if total := _val(general, "ImportoTotaleDocumento"):
        lines.append(f"Importo totale documento: {money(total)}")
    lines += [f"Causale: {c.text.strip()}" for c in _kids(general, "Causale") if c.text and c.text.strip()]
    for tax in _kids(general, "DatiRitenuta"):
        lines.append(f"Ritenuta {_val(tax, 'TipoRitenuta')}: {_plain(_val(tax, 'AliquotaRitenuta'))}%, "
                     f"{money(_val(tax, 'ImportoRitenuta'))}")
    for fund in _kids(general, "DatiCassaPrevidenziale"):
        lines.append(f"Cassa previdenziale {_val(fund, 'TipoCassa')}: {_plain(_val(fund, 'AlCassa'))}%, contributo "
                     f"{money(_val(fund, 'ImportoContributoCassa'))}")
    lines += _adjustments(general, money, loc)
    if stamp := _val(general, "DatiBollo", "ImportoBollo"):
        lines.append(f"{loc.say('invoice_stamp')}: {money(stamp)}")
    if rounding := _val(general, "Arrotondamento"):
        lines.append(f"{loc.say('invoice_rounding')}: {money(rounding)}")
    for ref in ("DatiOrdineAcquisto", "DatiContratto", "DatiConvenzione", "DatiFattureCollegate"):
        for item in _kids(_kid(body, "DatiGenerali"), ref):
            bits = [f"{label} {v}" for label, tag in (("documento", "IdDocumento"), ("CIG", "CodiceCIG"), ("CUP", "CodiceCUP"))
                    if (v := _val(item, tag))]
            lines.append(f"{ref[4:]}: {', '.join(bits)}" if bits else ref[4:])
    for note in _kids(_kid(body, "DatiGenerali"), "DatiDDT"):
        numbers = ", ".join(n.text.strip() for n in _kids(note, "RiferimentoNumeroLinea") if n.text and n.text.strip())
        date = f" ({_date(_val(note, 'DataDDT'))})" if _val(note, "DataDDT") else ""
        lines.append(f"{loc.say('invoice_delivery')} {_val(note, 'NumeroDDT')}{date}"
                     + (f", {loc.say('invoice_lines')} {numbers}" if numbers else ""))
    goods = _kid(body, "DatiBeniServizi")
    if rows := _kids(goods, "DettaglioLinee"):
        lines.append("Linee:")
        for row in rows:
            quantity = " ".join(b for b in (_plain(_val(row, "Quantita")) if _val(row, "Quantita") else "",
                                            _val(row, "UnitaMisura")) if b)
            tax, adjusted = _val(row, "AliquotaIVA"), ", ".join(_adjustments(row, money, loc))
            lines.append(f"{_val(row, 'NumeroLinea') or '-'}. {_val(row, 'Descrizione')}" + "".join([
                f" — {quantity}" if quantity else "", f" × {money(_val(row, 'PrezzoUnitario'))}" if _val(row, "PrezzoUnitario") else "",
                f" ({adjusted})" if adjusted else "",
                f" = {money(_val(row, 'PrezzoTotale'))}" if _val(row, "PrezzoTotale") else "",
                f" (IVA {_plain(tax)}%)" if _positive(tax) else f" ({_val(row, 'Natura')})" if _val(row, "Natura") else ""]))
    summaries = _kids(goods, "DatiRiepilogo")
    if summaries:
        lines.append("Riepilogo IVA:")
        for item in summaries:
            rate = f"aliquota {_plain(_val(item, 'AliquotaIVA'))}%" if _val(item, "AliquotaIVA") else "aliquota"
            nature = f" ({_val(item, 'Natura')})" if _val(item, "Natura") else ""
            rounded = f", {loc.say('invoice_rounding').lower()} {money(_val(item, 'Arrotondamento'))}" if _val(item, "Arrotondamento") else ""
            lines.append(f"- {rate}{nature}: imponibile {money(_val(item, 'ImponibileImporto'))}, imposta {money(_val(item, 'Imposta'))}{rounded}")
    for payment in _kids(body, "DatiPagamento"):
        terms = _val(payment, "CondizioniPagamento")
        for detail in _kids(payment, "DettaglioPagamento"):
            method = _val(detail, "ModalitaPagamento")
            bits = [_PAYMENT.get(method, method), _TERMS.get(terms, ""),
                    f"scadenza {_date(_val(detail, 'DataScadenzaPagamento'))}" if _val(detail, "DataScadenzaPagamento") else "",
                    money(_val(detail, "ImportoPagamento")) if _val(detail, "ImportoPagamento") else "",
                    f"IBAN {_val(detail, 'IBAN')}" if _val(detail, "IBAN") else ""]
            lines.append("Pagamento: " + ", ".join(b for b in bits if b))
    return lines, _declared(general, summaries, money, loc)


def fattura(root: ET.Element, loc: Locale) -> tuple[str, list[tuple[str, bytes]], list[str]]:
    """An electronic invoice as a person would read it, and the files it carries (the Allegati, base64 inside)."""
    header = _kid(root, "FatturaElettronicaHeader")
    lines = ["Fattura elettronica (FatturaPA)",
             f"Cedente/prestatore: {_party(_kid(header, 'CedentePrestatore'))}",
             f"Cessionario/committente: {_party(_kid(header, 'CessionarioCommittente'))}"]
    files: list[tuple[str, bytes]] = []
    notes: list[str] = []
    for body in _kids(root, "FatturaElettronicaBody"):
        found, said = _body(body, loc)
        lines += found
        notes += said
        for attached in _kids(body, "Allegati"):
            payload = _kid(attached, "Attachment")
            name = _val(attached, "NomeAttachment") or loc.say("name_attachment")
            text = (payload.text or "") if payload is not None else ""
            fmt = _val(attached, "FormatoAttachment").lower()
            if fmt and not name.lower().endswith("." + fmt):
                name += "." + fmt
            if len(text) > guard.limits().max_part_bytes * 4 // 3 + 4:
                notes.append(loc.say("attachment_too_large", name=name))
                continue
            try:
                files.append((guard.clean_name(name, loc.say("name_attachment")), base64.b64decode(_SPACES.sub("", text))))
            except (binascii.Error, ValueError):
                notes.append(loc.say("attachment_undecodable", name=name))
    return "\n".join(lines), files, notes
