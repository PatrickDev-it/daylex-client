"""End to end: one conversation that lives on its case file, against the running API.

    sudo /opt/paperagent/api/venv/bin/python -m evals.fascicolo_e2e [--parallel N]

A lawyer attaches a whole case at once (text PDF, scanned report, DOCX contract, notes, the notified .p7m)
and then keeps asking about it, turn after turn, without attaching anything again; later uploads one more
file through the upload endpoint, and finally asks for the atto. Every turn is checked for the facts that
only the attachments hold. --parallel N also runs N such conversations at once (OCR and runs together).
"""

from __future__ import annotations

import asyncio
import io
import re
import subprocess
import tempfile
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.kit.constants import OPPOSIZIONE_DI_GIORNI
from paperagent_server.kit.dates import date_pattern, show_date
from paperagent_server.legal.terms import ROME, deadline
from paperagent_server.protocol import ATTACHMENTS_PATH, Step

from .harness import b64, parser, render, upload

# -- the files ------------------------------------------------------------------------------------------


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_pdf(pages: list[list[str]]) -> bytes:
    """A PDF with a real text layer, one Helvetica line per entry."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
                            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        data = ("BT /F1 11 Tf 14 TL 60 780 Td " + " ".join(f"({_escape(line)}) Tj T*" for line in lines) + " ET").encode("cp1252")
        objects.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                       b"/Contents %d 0 R >>" % len(objects))
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def scanned_pdf(pages: list[list[str]]) -> bytes:
    """Pages that are only pictures of text, as a scanner makes them: readable through OCR alone."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=34)
    images = []
    for lines in pages:
        image = Image.new("L", (1654, 2339), 255)
        draw = ImageDraw.Draw(image)
        for i, line in enumerate(lines):
            draw.text((120, 150 + i * 56), line, fill=0, font=font)
        images.append(image)
    out = io.BytesIO()
    images[0].save(out, format="PDF", save_all=True, append_images=images[1:], resolution=200)
    return out.getvalue()


def docx(paragraphs: list[str]) -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{p}</w:t></w:r></w:p>' for p in paragraphs)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {ns}><w:body>{body}'
                                              "</w:body></w:document>")
    return out.getvalue()


def signed(data: bytes) -> bytes:
    """A CAdES .p7m envelope, as an atto notified via PEC arrives."""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", t / "k.pem", "-out",
                        t / "c.pem", "-days", "2", "-subj", "/CN=Cancelleria"], check=True, capture_output=True)
        (t / "in.pdf").write_bytes(data)
        subprocess.run(["openssl", "cms", "-sign", "-binary", "-nodetach", "-outform", "DER", "-in", t / "in.pdf",
                        "-signer", t / "c.pem", "-inkey", t / "k.pem", "-out", t / "out.p7m"], check=True,
                       capture_output=True)
        return (t / "out.p7m").read_bytes()


@dataclass(frozen=True)
class Timeline:
    """The case's dates, counted back from the day the eval runs, so the opposition term is still open as on the day the
    lawyer asks. Fixed 2024 dates drifted: once the term had passed the model rightly refused the atto (rfc/001)."""

    notified: date

    @classmethod
    def now(cls) -> Timeline:
        return cls(datetime.now(ROME).date() - timedelta(days=10))  # the server's Italian today

    def before(self, days: int) -> date:
        return self.notified - timedelta(days=days)

    @property
    def deadline(self) -> date:
        return deadline(self.notified, OPPOSIZIONE_DI_GIORNI)  # the server's own count: one rule, not two

    # The intervals of the original case: delivery, inspection, discovery, report (3 days, within 8), petition, decree.
    @property
    def delivered(self) -> date:
        return self.before(93)

    @property
    def inspected(self) -> date:
        return self.before(54)

    @property
    def discovered(self) -> date:
        return self.before(50)

    @property
    def reported(self) -> date:
        return self.before(47)

    @property
    def filed(self) -> date:
        return self.before(36)

    @property
    def issued(self) -> date:
        return self.before(21)


def case_files(t: Timeline) -> tuple[list[tuple[str, str, bytes]], bytes]:
    """The first attachments and the PEC uploaded later, dated by `t`."""
    year = t.filed.year
    decreto = text_pdf([
        ["TRIBUNALE DI MILANO", "Sezione VI civile", f"DECRETO INGIUNTIVO N. 4521/{year}", f"R.G. n. 18733/{year}",
         f"Il Giudice, letto il ricorso depositato da Alfa S.r.l. in data {show_date(t.filed)},",
         f"ritenuta la prova scritta del credito (fatture n. 12 e n. 15 del {t.delivered.year}),",
         "INGIUNGE a Beta S.p.A. di pagare alla ricorrente la somma di 27.950,00 euro",
         "oltre interessi moratori ex D.Lgs. 231/2002 dalle scadenze al saldo,",
         "e le spese della procedura liquidate in 1.200,00 euro per compensi."],
        ["Avverte l'ingiunto che puo' proporre opposizione entro quaranta giorni dalla notifica,",
         "ai sensi dell'art. 641 c.p.c., e che in mancanza il decreto diverra' esecutivo.",
         f"Milano, {show_date(t.issued)}  Il Giudice dott.ssa Rossi",
         f"RELATA DI NOTIFICA: notificato a Beta S.p.A. a mezzo PEC il {show_date(t.notified)}."],
    ])
    perizia = scanned_pdf([
        ["RELAZIONE TECNICA DI PARTE", "Ing. Marco Bianchi - incarico di Beta S.p.A.",
         "Oggetto: fornitura di 40 pannelli isolanti Alfa S.r.l.",
         f"Sopralluogo del {show_date(t.inspected)} presso lo stabilimento di Lodi.",
         "Si rilevano infiltrazioni e distacchi su 31 pannelli su 40.",
         "I difetti sono di fabbricazione e non dovuti alla posa.",
         "Costo stimato di sostituzione: 19.400,00 euro."],
    ])
    contratto = docx([
        "CONTRATTO DI FORNITURA", "Tra Alfa S.r.l. (fornitore) e Beta S.p.A. (acquirente) si conviene:",
        f"Art. 1 - Oggetto: fornitura di 40 pannelli isolanti modello ThermoX, consegnati il {show_date(t.delivered)}.",
        "Art. 5 - Garanzia: il fornitore garantisce i pannelli per 24 mesi dalla consegna.",
        "Art. 7 - I vizi devono essere denunciati entro 8 giorni dalla scoperta, a pena di decadenza.",
        "Art. 9 - Foro competente esclusivo: Tribunale di Milano.",
        "Prezzo complessivo: 27.950,00 euro IVA esclusa, pagamento a 60 giorni."])
    note = (f"Note del cliente Beta: le infiltrazioni sono state scoperte il {show_date(t.discovered)} dopo le piogge; "
            "abbiamo chiamato subito il perito. Il fornitore non ha mai risposto alle contestazioni.").encode()
    pec = text_pdf([[
        "Da: ufficio.legale@pec.beta.it  A: amministrazione@pec.alfa.it", f"Data: {show_date(t.reported)}",
        "Oggetto: fornitura pannelli ThermoX - denuncia vizi",
        f"Con la presente denunciamo i vizi dei pannelli consegnati il {show_date(t.delivered)}:",
        f"infiltrazioni e distacchi scoperti il {show_date(t.discovered)}. Ci riserviamo ogni azione.", "Beta S.p.A."]])
    first = [("decreto_ingiuntivo.pdf", "application/pdf", decreto),
             ("perizia_bianchi_scansione.pdf", "application/pdf", perizia),
             ("contratto_fornitura.docx",
              "application/vnd.openxmlformats-officedocument.wordprocessingml.document", contratto),
             ("note_cliente.txt", "text/plain", note),
             ("decreto_notificato.pdf.p7m", "application/pkcs7-mime", signed(decreto))]
    return first, pec


# -- the conversation -----------------------------------------------------------------------------------

@dataclass
class Turn:
    prompt: str
    expect: list[str]                 # regexes the reply or the document must match
    attach: list[tuple[str, str, bytes]] = field(default_factory=list)  # sent inline with the run
    by_name: list[str] = field(default_factory=list)                    # uploaded before, sent by name
    upload: list[tuple[str, str, bytes]] = field(default_factory=list)  # through the upload endpoint first
    forbid: list[str] = field(default_factory=list)  # regexes the document must not match
    reply: str = ""
    doc_text: str = ""
    statuses: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    seconds: float = 0.0

    def missing(self) -> list[str]:
        text = f"{self.reply}\n{self.doc_text}"
        return ([e for e in self.expect if not re.search(e, text, re.IGNORECASE)]
                + [f"VIETATO {f}: «{self.doc_text[max(0, m.start() - 60):m.end() + 20]}»" for f in self.forbid
                   if (m := re.search(f, self.doc_text, re.IGNORECASE))])


def conversation(t: Timeline | None = None) -> list[Turn]:
    t = t or Timeline.now()
    first, pec = case_files(t)
    year = t.filed.year
    return [
        Turn("Ti allego il decreto ingiuntivo notificato al nostro cliente Beta S.p.A., la perizia di parte, il contratto "
             "e le note del cliente. Riassumimi la situazione: chi chiede cosa e a che titolo, quando è stato notificato "
             "il decreto ed entro quale data dobbiamo proporre opposizione.",
             [r"27\.950", date_pattern(t.notified), date_pattern(t.deadline), r"Alfa"],
             attach=first),
        Turn("Cosa dice la perizia sui pannelli difettosi e quanto costerebbe sostituirli?",
             [r"\b31\b", r"19\.400", r"perizia"]),
        Turn("Ho caricato anche la PEC di contestazione. Secondo il contratto entro quanto andavano denunciati i vizi? "
             "La nostra denuncia è stata tempestiva?",
             [r"\b8\b|otto", date_pattern(t.reported), date_pattern(t.discovered), r"tempestiv"],
             by_name=["pec_contestazione.pdf"], upload=[("pec_contestazione.pdf", "application/pdf", pec)]),
        Turn("Redigi l'atto di citazione in opposizione al decreto ingiuntivo per Beta S.p.A., facendo valere i vizi "
             "documentati dalla perizia e la denuncia tempestiva.",
             [rf"4521/{year}|18733/{year}", r"27\.950", r"Tribunale di Milano", r"149[05]", r"\b31\b",
              date_pattern(t.reported), date_pattern(t.notified)],
             # doc. 4 is the client's own notes: read for the facts, never produced.
             forbid=[r"notificat\w*[^.\n]{0,40}\[data\]", r"\.(?:pdf|docx|txt)\b", r"\(doc\.\s*4\)"]),
    ]


async def play(client: httpx.AsyncClient, session: str, turns: list[Turn]) -> list[Turn]:
    history: list[dict[str, str]] = []
    sim = DocSim(None)
    for turn in turns:
        started = time.monotonic()
        for name, mime, data in turn.upload:
            r = await upload(client, session, name, mime, data)
            turn.statuses.append(f"upload {name}: {r.status_code} {r.json().get('line', r.text)[:160]}")
        attachments = [{"name": n, "mimeType": m, "data": b64(d)} for n, m, d in turn.attach]
        attachments += [{"name": n, "mimeType": "application/pdf", "data": ""} for n in turn.by_name]
        reply = await agent.run(client, agent.body(session, turn.prompt, sim.doc, on_page=False,
                                                   attachments=attachments, history=history), sim.execute)
        turn.errors += reply.errors
        if reply.status_code != 200:
            return turns[:turns.index(turn) + 1]
        turn.reply = reply.text
        turn.tools += [t.name for t in reply.tools]
        for status in reply.statuses:
            turn.statuses.append(status["label"])
            if status.get("kind") == Step.DRAFT_REJECTED:
                turn.rejected.append(status["detail"][:300])
            elif status.get("detail"):
                turn.statuses.append(f"  ({status['detail'][:200]})")
        turn.doc_text = render(sim) if sim.doc else ""
        turn.seconds = round(time.monotonic() - started, 1)
        history += [{"role": "user", "text": turn.prompt}, {"role": "assistant", "text": turn.reply.strip()}]
    return turns


def report(session: str, turns: list[Turn], verbose: bool) -> tuple[int, int]:
    hits = total = 0
    for i, turn in enumerate(turns, 1):
        missing = turn.missing()
        total += (len(turn.expect) + len(turn.forbid))
        hits += (len(turn.expect) + len(turn.forbid)) - len(missing)
        flag = "OK " if not missing and not turn.errors else "KO "
        print(f"{flag} [{session[-6:]}] turno {i}  {turn.seconds:6.1f}s  {(len(turn.expect) + len(turn.forbid)) - len(missing)}/{(len(turn.expect) + len(turn.forbid))}"
              f"  tools={','.join(turn.tools) or '-'}  respinte={len(turn.rejected)}"
              + (f"  MANCA: {missing}" if missing else "") + (f"  ERRORI: {turn.errors}" if turn.errors else ""))
        if verbose:
            for status in turn.statuses:
                print(f"      · {status}")
            for rejection in turn.rejected:
                print(f"      ↩ {rejection}")
            print("      " + turn.reply.strip().replace("\n", "\n      ")[:1800])
            if turn.doc_text and i == len(turns):
                print("      --- documento ---\n      " + turn.doc_text.replace("\n", "\n      ")[:3500])
    return hits, total


async def main() -> int:
    args = parser(repeat=False)
    args.add_argument("--parallel", type=int, default=1)
    args.add_argument("--keep", action="store_true", help="keep the case files (default: delete them)")
    args.add_argument("--verbose", action="store_true", help="statuses, replies and the atto of every conversation")
    options = args.parse_args()
    async with agent.connect(options.url, options.token_file, timeout=600) as client:
        server = await agent.provenance(client)
        sessions = [f"e2e-fascicolo-{uuid.uuid4().hex[:8]}" for _ in range(options.parallel)]
        started = time.monotonic()
        results = await asyncio.gather(*(play(client, s, conversation()) for s in sessions))
        wall = time.monotonic() - started
        hits = total = 0
        for session, turns in zip(sessions, results):
            h, t = report(session, turns, verbose=options.parallel == 1 or options.verbose)
            hits += h
            total += t
            cards = (await client.get(ATTACHMENTS_PATH.format(session_id=session))).json()
            print(f"    fascicolo: {len(cards)} documenti: " + "; ".join(c["name"] for c in cards))
            if not options.keep:
                await client.delete(ATTACHMENTS_PATH.format(session_id=session))
        print(f"\nfatti trovati {hits}/{total} · {options.parallel} conversazioni · wall {wall:.0f}s")
        print(agent.describe(server))
        return agent.verdict(hits, total)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
