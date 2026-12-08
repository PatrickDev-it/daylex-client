"""HTML and XML as the text a person would read. HTML is scanned by hand: the standard parser backtracks on unclosed
comments and tags until a file of a few hundred kilobytes takes minutes, and these files come from strangers. XML is
read through `guard`'s limits. An Italian electronic invoice (FatturaPA) is told as an invoice, in the Italian terms
and number format of its own specification whatever the locale: they name what the schema names, and have no
faithful translation; only the notes about it follow the locale."""

from __future__ import annotations

import base64
import binascii
import html
import re
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET

from . import guard
from .guard import Budget, local
from .locales import Locale

_BLOCK = frozenset(["address", "article", "aside", "blockquote", "br", "caption", "dd", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "title", "tr", "ul"])
_HIDDEN = frozenset(["script", "style", "head", "template", "noscript", "svg"])
_NAME = re.compile(r"(/?)([A-Za-z][A-Za-z0-9:-]*)")
_ENDS = {name: re.compile(rf"</{name}\b", re.IGNORECASE) for name in _HIDDEN}
_ENDS["head"] = re.compile(r"</head\b|<body\b", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


def html_text(source: str) -> str:
    """Readable text of an HTML page: no scripts or styles, a line for each block, cells joined by " | ", entities
    decoded. Every step moves forward over text it has not seen, so no input costs more than its length."""
    out: list[str] = []
    i, n, gt, pre = 0, len(source), -1, 0

    def put(piece: str) -> None:
        if piece:
            out.append(piece)

    def line_has_text() -> bool:
        return bool(out) and not out[-1].endswith("\n")

    while i < n:
        j = source.find("<", i)
        j = n if j < 0 else j
        if j > i:
            chunk = html.unescape(source[i:j])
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
                put(html.unescape(source[j:]))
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
    lines = [line.strip() for line in "".join(out).split("\n")]
    return "\n".join(line for k, line in enumerate(lines) if line or (k and lines[k - 1])).strip()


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


def _money(text: str) -> str:
    """1234.5 -> "1.234,50 €"; a price of more decimals keeps them."""
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return text
    cents = value.quantize(Decimal("0.01"))
    return format(cents if value == cents else value.normalize(), ",f").translate({ord(","): ".", ord("."): ","}) + " €"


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


def _body(body: ET.Element) -> list[str]:
    general = _kid(body, "DatiGenerali", "DatiGeneraliDocumento")
    kind = _val(general, "TipoDocumento")
    lines = [(f"Documento {kind}{f' ({_DOCUMENT[kind]})' if kind in _DOCUMENT else ''} n. {_val(general, 'Numero')} del "
              f"{_date(_val(general, 'Data'))}, divisa {_val(general, 'Divisa') or 'EUR'}")]
    if total := _val(general, "ImportoTotaleDocumento"):
        lines.append(f"Importo totale documento: {_money(total)}")
    lines += [f"Causale: {c.text.strip()}" for c in _kids(general, "Causale") if c.text and c.text.strip()]
    for tax in _kids(general, "DatiRitenuta"):
        lines.append(f"Ritenuta {_val(tax, 'TipoRitenuta')}: {_plain(_val(tax, 'AliquotaRitenuta'))}%, "
                     f"{_money(_val(tax, 'ImportoRitenuta'))}")
    for fund in _kids(general, "DatiCassaPrevidenziale"):
        lines.append(f"Cassa previdenziale {_val(fund, 'TipoCassa')}: {_plain(_val(fund, 'AlCassa'))}%, contributo "
                     f"{_money(_val(fund, 'ImportoContributoCassa'))}")
    for ref in ("DatiOrdineAcquisto", "DatiContratto", "DatiConvenzione", "DatiFattureCollegate"):
        for item in _kids(_kid(body, "DatiGenerali"), ref):
            bits = [f"{label} {v}" for label, tag in (("documento", "IdDocumento"), ("CIG", "CodiceCIG"), ("CUP", "CodiceCUP"))
                    if (v := _val(item, tag))]
            lines.append(f"{ref[4:]}: {', '.join(bits)}" if bits else ref[4:])
    goods = _kid(body, "DatiBeniServizi")
    if rows := _kids(goods, "DettaglioLinee"):
        lines.append("Linee:")
        for row in rows:
            quantity = " ".join(b for b in (_plain(_val(row, "Quantita")) if _val(row, "Quantita") else "",
                                            _val(row, "UnitaMisura")) if b)
            tax = _val(row, "AliquotaIVA")
            lines.append(f"{_val(row, 'NumeroLinea') or '-'}. {_val(row, 'Descrizione')}" + "".join([
                f" — {quantity}" if quantity else "", f" × {_money(_val(row, 'PrezzoUnitario'))}" if _val(row, "PrezzoUnitario") else "",
                f" = {_money(_val(row, 'PrezzoTotale'))}" if _val(row, "PrezzoTotale") else "",
                f" (IVA {_plain(tax)}%)" if _positive(tax) else f" ({_val(row, 'Natura')})" if _val(row, "Natura") else ""]))
    if summaries := _kids(goods, "DatiRiepilogo"):
        lines.append("Riepilogo IVA:")
        for item in summaries:
            rate = f"aliquota {_plain(_val(item, 'AliquotaIVA'))}%" if _val(item, "AliquotaIVA") else "aliquota"
            nature = f" ({_val(item, 'Natura')})" if _val(item, "Natura") else ""
            lines.append(f"- {rate}{nature}: imponibile {_money(_val(item, 'ImponibileImporto'))}, imposta {_money(_val(item, 'Imposta'))}")
    for payment in _kids(body, "DatiPagamento"):
        terms = _val(payment, "CondizioniPagamento")
        for detail in _kids(payment, "DettaglioPagamento"):
            method = _val(detail, "ModalitaPagamento")
            bits = [_PAYMENT.get(method, method), _TERMS.get(terms, ""),
                    f"scadenza {_date(_val(detail, 'DataScadenzaPagamento'))}" if _val(detail, "DataScadenzaPagamento") else "",
                    _money(_val(detail, "ImportoPagamento")) if _val(detail, "ImportoPagamento") else "",
                    f"IBAN {_val(detail, 'IBAN')}" if _val(detail, "IBAN") else ""]
            lines.append("Pagamento: " + ", ".join(b for b in bits if b))
    return lines


def fattura(root: ET.Element, loc: Locale) -> tuple[str, list[tuple[str, bytes]], list[str]]:
    """An electronic invoice as a person would read it, and the files it carries (the Allegati, base64 inside)."""
    header = _kid(root, "FatturaElettronicaHeader")
    lines = ["Fattura elettronica (FatturaPA)",
             f"Cedente/prestatore: {_party(_kid(header, 'CedentePrestatore'))}",
             f"Cessionario/committente: {_party(_kid(header, 'CessionarioCommittente'))}"]
    files: list[tuple[str, bytes]] = []
    notes: list[str] = []
    for body in _kids(root, "FatturaElettronicaBody"):
        lines += _body(body)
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
