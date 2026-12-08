import asyncio
import hashlib
import logging
import sys
import threading
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from doc_extract import samples as fx
from fastapi.testclient import TestClient

from daylex_server.casefile import fascicolo, ocr
from daylex_server.kit.config import read_env_file
from daylex_server.kit.ingestion import IngestionQueue
from daylex_server.ocr_worker import create_app, minicpm


def test_original_variants_preserved_and_deleted(tmp_path):
    store = fascicolo.Store(str(tmp_path))
    data = ("Contratto: consegna entro trenta giorni. " * 15).encode()
    store.add("s", "atto.txt", "text/plain", data)
    store.add("s", "copia.txt", "text/plain", data+b" ")
    files = store._files("s")
    with store._case("s") as db:
        rows = db.execute("SELECT sha,data,doc_id FROM uploads").fetchall()
        assert len(rows) == 2 and all(r[1] is None and r[2] for r in rows)
    assert all(hashlib.sha256((files / r[0]).read_bytes()).hexdigest() == r[0] for r in rows)
    store.delete("s", "atto.txt")
    with store._case("s") as db:
        assert db.execute("SELECT count(*) FROM uploads").fetchone()[0] == 1
    assert len(list(files.iterdir())) == 1
    store.delete("s", "copia.txt")
    with store._case("s") as db:
        assert db.execute("SELECT count(*) FROM uploads").fetchone()[0] == 0
    assert not list(files.iterdir()) and not list(store._spool("s").iterdir())


def test_unread_and_omitted_are_not_complete(tmp_path, monkeypatch):
    extracted = fascicolo.Extracted(["Testo leggibile.", ""], total_pages=3, quality=[
        {"page": 1, "method": "native", "status": "read", "confidence": None},
        {"page": 2, "method": "ocr", "status": "failed", "confidence": None}])
    monkeypatch.setattr(fascicolo, "extract_file", lambda *args: extracted)
    store = fascicolo.Store(str(tmp_path))
    card = store.add("s", "atto.pdf", "application/pdf", b"test")
    assert card["coverage"]["omitted"] == 1 and not card["coverage"]["complete"]
    assert "TESTO COMPLETO" not in store.context("s", "spiega", set())[0]
    assert "omesse: 1" in store.coverage_tool("s")["summary"]
    assert "[2]" in store.coverage_tool("s")["summary"]
    supplied = store.coverage_tool("s", supplied={1: {1}})["summary"]
    assert "Nessun passaggio fornito in questo turno dalle unità: [2]" in supplied


_PICTURE = ("word/media/image1.png", fx.PNG)
_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_a_picture_is_said_omitted_and_never_makes_the_text_incomplete(tmp_path):
    # rfc/107: `complete` is the text's alone; what the readers left out is its own list, in the coverage.
    data = fx.docx("<w:p><w:r><w:t>Il contratto è stato firmato.</w:t></w:r></w:p>", _PICTURE)
    found = fascicolo.extract("atto.docx", _WORD, data)
    assert (found.content_complete, found.omitted_objects) == (True, ("image",))
    coverage = found.coverage()
    assert (coverage["complete"], coverage["unextracted_content"], coverage["omitted_objects"]) == (True, False, ["image"])
    assert coverage["omitted"] == 0  # the key of the pages the reading did not reach is not this one
    store = fascicolo.Store(str(tmp_path))
    store.add("s", "atto.docx", _WORD, data)
    assert "contenuto non testuale non trascritto (immagini)" in store.coverage_tool("s")["summary"]
    assert store.review_coverage("s", {}) == (False, 1)  # the page was not delivered yet; the picture is not counted


def test_an_embedded_object_is_text_missing_and_a_picture_in_a_mail_attachment_is_still_a_picture():
    embedded = fx.docx("<w:p><w:r><w:t>Vedi tabella.</w:t></w:r></w:p>", ("word/embeddings/oleObject1.bin", b"\x00"))
    assert fascicolo.extract("atto.docx", _WORD, embedded).content_complete is False
    mail = EmailMessage()
    mail["Subject"] = "Atto"
    mail.set_content("Si allega l'atto.\n")
    mail.add_attachment(fx.docx("<w:p><w:r><w:t>Il contratto è stato firmato.</w:t></w:r></w:p>", _PICTURE),
                        maintype="application", subtype=_WORD.split("/")[1], filename="atto.docx")
    found = fascicolo.extract("atto.eml", "message/rfc822", mail.as_bytes())
    assert (found.omitted_objects, found.content_complete) == (("image",), True)
    assert found.coverage()["omitted_objects"] == ["image"]


def test_long_page_continuation_does_not_lose_text(tmp_path, monkeypatch):
    text = "a" * 9000 + " FINE DOCUMENTO"
    monkeypatch.setattr(fascicolo, "extract_file", lambda *args: fascicolo.Extracted([text]))
    store = fascicolo.Store(str(tmp_path))
    store.add("s", "atto.txt", "text/plain", b"test")
    result = store.read_tool("s", "atto.txt", "1")["summary"]
    import re
    offset = int(re.search(r"offset=(\d+)", result)[1])
    rest = store.read_tool("s", "atto.txt", "1", offset)["summary"]
    assert "FINE DOCUMENTO" in rest
    assert result.count("a") + rest.count("a") >= len(text) - 14


def test_reupload_retries_failed_ocr_without_changing_source_or_number(tmp_path, monkeypatch):
    monkeypatch.setattr(fascicolo, "MAX_DOCS", 1)
    outcomes = iter([fascicolo.Extracted([""], quality=[{"page": 1, "method": "ocr", "status": "failed"}]),
                     fascicolo.Extracted(["Istanza di fissazione udienza."], quality=[
                         {"page": 1, "method": "ocr", "status": "read"}])])
    monkeypatch.setattr(fascicolo, "extract_file", lambda *args: next(outcomes))
    store = fascicolo.Store(str(tmp_path))
    first = store.add("s", "atto.png", "image/png", b"image")
    second = store.add("s", "atto.png", "image/png", b"image")
    assert first["sourceId"] == second["sourceId"] and first["index"] == second["index"]
    assert not first["coverage"]["complete"] and second["coverage"]["complete"]
    assert "fissazione" in store.search_tool("s", "fissazione")["summary"]


class FakePageOcr:
    """page_ocr's surface (modules/page_ocr) without Paddle or a model server: `pages` are what `read` returns."""

    class ReadError(RuntimeError):
        pass

    def __init__(self, *pages):
        self.pages, self.settings, self.deadlines = list(pages), [], []
        self.Page = lambda text, regions, unread, cut=0, notes=(): SimpleNamespace(
            text=text, regions=regions, unread=unread, cut=cut, notes=notes)
        self.Settings = lambda **named: named  # by name only: a field given by position can land in the wrong one

    def PageReader(self, settings):
        self.settings.append(settings)

        def read(image, *, deadline_s):  # a worker that forgets the page's time fails here
            self.deadlines.append(deadline_s)
            page = self.pages.pop(0)
            if isinstance(page, Exception):
                raise page
            return page
        return SimpleNamespace(read=read)


ENV = {"OCR_MODEL_PORT": "8087", "OCR_MODEL_ALIAS": "minicpm-ocr", "OCR_LAYOUT_DIR": "/opt/daylex/ocr/models/layout",
       "OCR_UPRIGHT_DIR": "", "OCR_LAYOUT_DEVICE": "cpu", "OCR_MODEL_PARALLEL": "2", "OCR_MODEL_CTX_SIZE": "16384",
       "RUNTIME_DIRECTORY": "/run/daylex-ocr"}


def test_the_worker_engine_tells_a_page_with_unread_regions_from_a_whole_one(monkeypatch):
    fake = FakePageOcr()
    fake.pages = [fake.Page("| Scadenza | Importo |\nAtto", 3, 0), fake.Page("Atto", 3, 1), fake.Page("", 2, 0),
                  fake.Page("", 2, 2), fake.ReadError("minicpm request failed until timeout (30s)")]
    monkeypatch.setitem(sys.modules, "page_ocr", fake)
    read = minicpm(ENV)
    assert fake.settings == [{"server_url": "http://127.0.0.1:8087", "model": "minicpm-ocr",
                              "layout_model_dir": Path("/opt/daylex/ocr/models/layout"), "upright_dir": None,
                              "device": "cpu", "pages_at_once": ocr.WORKERS, "regions_at_once": 2,
                              "work_dir": Path("/run/daylex-ocr"), "context_tokens": 8192}]  # 16384 over 2 slots
    whole, partial, blank, lost, failed = (read(b"png") for _ in range(5))
    assert fake.deadlines == [ocr.PAGE_TIMEOUT_S] * 5  # the page's time is the worker's own, once, for all its regions
    assert (whole.status, whole.words, whole.mean_confidence, whole.outcome()) == ("read", 6, None, "read")
    assert (partial.status, partial.outcome(), partial.reason) == ("read", "uncertain", ocr.UNREAD_REGIONS)
    assert (blank.status, lost.status, failed.status, failed.reason) == ("empty", "failed", "failed", "engine_error")


def test_the_layout_reader_and_its_deformation_correction_are_the_ones_ocr_env_names(monkeypatch):
    """rfc/070: PP-DocLayoutV4 with the page deformation correction, named in ocr.env; left out, page_ocr's V3."""
    fake = FakePageOcr()
    monkeypatch.setitem(sys.modules, "page_ocr", fake)
    minicpm(ENV | {"OCR_LAYOUT_PROVIDER": "ppdoclayout4_paddlex", "OCR_LAYOUT_DEFORM": "1"})
    minicpm(ENV | {"OCR_LAYOUT_PROVIDER": "", "OCR_LAYOUT_DEFORM": "0"})
    assert [(s.get("layout_provider"), s.get("layout_deform")) for s in fake.settings] == [
        ("ppdoclayout4_paddlex", True), (None, None)]
    deployed = read_env_file(Path(__file__).resolve().parents[1] / "deploy" / "ocr.env")
    v4 = deployed.get("OCR_LAYOUT_PROVIDER") == "ppdoclayout4_paddlex"
    assert ("V4" in Path(deployed["OCR_LAYOUT_DIR"]).name) == v4  # the reader of the weights in the folder named
    assert deployed.get("OCR_LAYOUT_DEFORM", "0") == "0" or v4  # only V4 corrects a page's deformation


def test_a_page_with_a_region_the_model_server_cut_short_is_uncertain_never_read_whole(monkeypatch):
    """rfc/068: on 08-12 a table of 70 rows stopped at the server's slot gave 29 of them whole, and the page said read."""
    fake = FakePageOcr()
    fake.pages = [fake.Page("| 1 | Atto |\n| 2 |", 3, 0, 1), fake.Page("| 1 | Atto |", 3, 1, 1), fake.Page("", 1, 0, 1)]
    monkeypatch.setitem(sys.modules, "page_ocr", fake)
    read = minicpm(ENV)
    cut, both, nothing = (read(b"png") for _ in range(3))
    assert (cut.status, cut.outcome(), cut.reason) == ("read", "uncertain", ocr.CUT_REGIONS)
    assert (both.outcome(), both.reason) == ("uncertain", ocr.UNREAD_REGIONS)  # the larger loss names the page
    assert (nothing.status, nothing.reason) == ("failed", ocr.CUT_REGIONS)


def test_a_page_the_layout_model_found_no_region_on_is_uncertain_never_empty_or_read(monkeypatch):
    """rfc/095: a blank sheet and a layout that failed give the same empty text; the case file calls neither of them
    read. A page with regions and nothing in them stays empty."""
    fake = FakePageOcr()
    fake.pages = [fake.Page("", 0, 0), fake.Page("", 2, 0)]
    monkeypatch.setitem(sys.modules, "page_ocr", fake)
    read = minicpm(ENV)
    none, blank = read(b"png"), read(b"png")
    assert (none.status, none.reason, none.text, none.outcome()) == (ocr.NO_REGIONS, ocr.NO_REGIONS, "", "uncertain")
    assert (blank.status, blank.outcome()) == ("empty", "empty")


def test_the_api_takes_the_status_of_a_page_with_no_region_from_the_worker_and_no_other_it_does_not_know(monkeypatch):
    monkeypatch.setenv("OCR_WORKER_SOCKET", "/run/daylex-ocr/ocr.sock")
    answers = iter([ocr.OcrResult(status=ocr.NO_REGIONS, reason=ocr.NO_REGIONS).wire(),
                    ocr.OcrResult(status="other").wire()])
    monkeypatch.setattr(ocr.httpx, "HTTPTransport", lambda uds: httpx.MockTransport(
        lambda request: httpx.Response(200, json=next(answers))))
    none, odd = ocr.read_page(b"png"), ocr.read_page(b"png")
    assert (none.status, none.reason, none.outcome()) == (ocr.NO_REGIONS, ocr.NO_REGIONS, "uncertain")
    assert (odd.status, odd.reason) == ("failed", "worker_unavailable")


def test_a_page_is_read_within_the_workers_time_and_what_befell_it_besides_its_words_is_logged_as_codes(
        monkeypatch, caplog):
    fake = FakePageOcr()
    fake.pages = [fake.Page("Atto", 3, 2, 0, ("deadline",))]
    monkeypatch.setitem(sys.modules, "page_ocr", fake)
    with caplog.at_level(logging.WARNING, logger="daylex.ocr"):
        late = minicpm(ENV)(b"png")
    assert fake.deadlines == [ocr.PAGE_TIMEOUT_S]
    assert (late.status, late.outcome(), late.reason) == ("read", "uncertain", ocr.UNREAD_REGIONS)
    assert [r.getMessage() for r in caplog.records if r.name == "daylex.ocr"] == ["page read with notes: deadline"]


def test_the_worker_builds_its_engine_once_and_a_failed_start_stops_it():
    built = []

    def make():
        built.append(1)
        return lambda _: ocr.OcrResult("Atto", "read", None, 1)
    with TestClient(create_app(make_engine=make)) as client:
        assert [client.post("/page", content=b"png").json()["text"] for _ in range(3)] == ["Atto"] * 3
    assert built == [1]

    def unreachable():
        raise RuntimeError("no llamacpp endpoint became ready within 60s")
    with pytest.raises(RuntimeError, match="became ready"), TestClient(create_app(make_engine=unreachable)):
        pass


def test_no_page_is_read_outside_the_isolated_worker(monkeypatch):
    monkeypatch.delenv("OCR_WORKER_SOCKET", raising=False)
    assert (ocr.read_page(b"image").reason, fascicolo.ocr_available()) == ("engine_unavailable", False)
    monkeypatch.setenv("OCR_WORKER_SOCKET", "/nonexistent/daylex.sock")
    assert (ocr.read_page(b"image").status, ocr.read_page(b"image").reason) == ("failed", "worker_unavailable")
    assert not hasattr(ocr, "recognize") and fascicolo.ocr_available()


def test_worker_serves_scores_and_rejects_saturation():
    with TestClient(create_app(lambda _: ocr.OcrResult("Atto", "read", 88, 1))) as client:
        assert client.post("/page", content=b"image").json()["mean_confidence"] == 88
        client.app.state.pending = 12
        assert client.post("/page", content=b"image").status_code == 429
        client.app.state.pending = 0


def test_cancelled_upload_keeps_capacity_until_thread_finishes():
    async def scenario():
        started, finish = threading.Event(), threading.Event()
        queue = IngestionQueue(1, 1, waiting=0)
        def slow():
            started.set()
            finish.wait(3)
        task = asyncio.create_task(queue.run(slow))
        await asyncio.to_thread(started.wait, 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        try:
            with pytest.raises(RuntimeError):
                await queue.run(lambda: None)
        finally:
            finish.set()
            queue.close()
    asyncio.run(scenario())


def test_a_figure_is_found_however_the_page_writes_it_and_never_inside_a_longer_one(tmp_path, monkeypatch):
    # 07-12 fidelity: "1.250,00" found 11.250,00 as an exact hit, and 27950 or 31.03.2024 found nothing.
    pages = ["Bonifico fornitore del 14/03/2024: importo 27.950,00.", "Commissioni 11.250,00 addebitate il 15/03/2024.",
             "Saldo finale euro 1.250 al 31/03/2024.", "Pratica n. 1234/2025, art. 2770 c.c., anno 1950."]
    monkeypatch.setattr(fascicolo, "extract_file", lambda *args: fascicolo.Extracted(pages, quality=[
        {"page": n, "method": "native", "status": "read"} for n in range(1, 5)]))
    store = fascicolo.Store(str(tmp_path))
    store.add("s", "estratto.pdf", "application/pdf", b"x")
    with store._case("s") as db:
        def exact(query: str) -> list[int]:
            return sorted({r["page"] for r in store._search(db, query, None, 10) if r["exact"]})
        assert [exact(q) for q in ("27950", "27.950,00", "27950,00", "1250", "1.250,00", "11.250")] == [
            [1], [1], [1], [3], [3], [2]]
        assert [exact(q) for q in ("14 marzo 2024", "31.03.2024", "1234/2025", "950", "art. 2770")] == [
            [1], [3], [4], [], []]
