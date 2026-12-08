"""Files of a court case of any length (rfc/051): sent in chunks, kept on disk, read whole, shown one page at a time,
and the same queue and memory for every caller, never a quota of one."""
import asyncio
import base64
import os
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_config import deploy_env
from test_sources import one_page_text, sample_pdf

from daylex_server import access
from daylex_server import app as api
from daylex_server.access import AccessKeys
from daylex_server.agent.runs import RunManager
from daylex_server.casefile import fascicolo, ocr
from daylex_server.casefile.fascicolo import AttachmentError, Store, UploadOffset
from daylex_server.kit.config import Settings
from daylex_server.kit.ingestion import IngestionBusy, IngestionQueue
from daylex_server.kit.limits import MAX_FILE_BYTES

CHUNK = 500


class CaseRuns:
    """The case-file half of RunManager, with its own methods: no model, no library."""

    _case_files = RunManager._case_files
    begin_upload = RunManager.begin_upload
    upload_chunk = RunManager.upload_chunk
    add_attachment = RunManager.add_attachment
    finish_upload = RunManager.finish_upload
    continue_ocr = RunManager.continue_ocr
    _read_left = RunManager._read_left

    def __init__(self, store: Store) -> None:
        self.store = store
        self.ingestion = IngestionQueue()
        self._ocr: dict = {}


@pytest.fixture
def http(tmp_path, monkeypatch):
    keys = tmp_path / "keys.tsv"
    access.write(keys, [(access.digest("rossi"), "Rossi", "2026-11-20"),
                        (access.digest("bianchi"), "Bianchi", "2026-11-20")])
    store = Store(str(tmp_path / "cases"))
    monkeypatch.setattr(fascicolo, "UPLOAD_CHUNK_BYTES", CHUNK)
    monkeypatch.setattr(api, "UPLOAD_CHUNK_BYTES", CHUNK)
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(deploy_env()), raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys(str(keys)), raising=False)
    monkeypatch.setattr(api.app.state, "runs", CaseRuns(store), raising=False)
    monkeypatch.setattr(api.app.state, "bodies", api.BodyBudget(api.BODY_BUDGET_BYTES), raising=False)
    client = TestClient(api.app)

    def call(method, path, key="rossi", headers=None, **kwargs):
        return client.request(method, "/v1/sessions/s1" + path,
                              headers={"Authorization": f"Bearer {key}", **(headers or {})}, **kwargs)

    return SimpleNamespace(call=call, store=store)


def test_a_file_sent_in_chunks_is_read_like_one_sent_whole_and_resumes_where_it_stopped(http):
    pdf = sample_pdf()
    begun = http.call("POST", "/uploads", json={"name": "ricorso.pdf", "mimeType": "application/pdf", "size": len(pdf)})
    assert begun.status_code == 200 and begun.json()["received"] == 0 and begun.json()["chunkBytes"] == CHUNK
    chunk = "/uploads/" + begun.json()["id"]

    def put(offset, data, key="rossi"):
        return http.call("PUT", chunk, key, params={"offset": offset}, content=data)

    assert put(0, pdf[:CHUNK]).json() == {"received": CHUNK}
    again = put(0, pdf[:CHUNK])  # the answer to the first was lost: the app resumes from what arrived
    assert again.status_code == 409 and again.json()["received"] == CHUNK
    assert put(CHUNK, pdf[CHUNK:2 * CHUNK + 1]).status_code == 413
    assert put(CHUNK, pdf[CHUNK:2 * CHUNK], key="bianchi").status_code == 404
    early = http.call("POST", chunk + "/complete")
    assert early.status_code == 422 and "per intero" in early.json()["detail"]
    for offset in range(CHUNK, len(pdf), CHUNK):
        assert put(offset, pdf[offset:offset + CHUNK]).json()["received"] == min(len(pdf), offset + CHUNK)
    card = http.call("POST", chunk + "/complete").json()
    assert card["name"] == "ricorso.pdf" and card["pages"] == 2 and card["coverage"]["complete"]
    assert http.call("GET", "/source/file", params={"name": "ricorso.pdf"}).content == pdf
    assert "Pagina 1" in one_page_text(http.call("GET", "/source/file", params={"name": "ricorso.pdf", "page": 1}).content)
    assert http.call("POST", chunk + "/complete").status_code == 404
    assert not list(http.store._spool("Rossi/s1").iterdir())


def test_an_upload_is_refused_at_its_start_past_the_largest_file_or_with_a_forged_id(http):
    too_large = http.call("POST", "/uploads", json={"name": "a.pdf", "size": MAX_FILE_BYTES + 1})
    assert too_large.status_code == 422
    assert http.call("PUT", "/uploads/" + "0" * 32, params={"offset": 0}, content=b"x").status_code == 404
    assert http.call("PUT", "/uploads/" + "x" * 32, params={"offset": 0}, content=b"x").status_code == 404
    assert http.call("POST", "/uploads/" + "0" * 32 + "/complete").status_code == 404


def test_the_disk_reserve_refuses_a_file_before_a_byte_of_it_is_written(tmp_path, monkeypatch):
    store = Store(str(tmp_path))
    monkeypatch.setattr(fascicolo, "DISK_RESERVE_BYTES", 10**18)
    for start in (lambda: store.begin_upload("s", "atto.pdf", "", 10), lambda: store.add("s", "a.txt", "", b"Atto")):
        with pytest.raises(AttachmentError, match="spazio insufficiente"):
            start()
    assert not store._spool("s").exists()


def test_a_chunk_past_the_declared_size_or_at_another_offset_changes_nothing(tmp_path):
    store = Store(str(tmp_path))
    upload = store.begin_upload("s", "atto.txt", "text/plain", 6)["id"]
    assert store.upload_chunk("s", upload, 0, b"Atto") == 4
    with pytest.raises(UploadOffset) as moved:
        store.upload_chunk("s", upload, 2, b"to")
    assert moved.value.received == 4
    with pytest.raises(AttachmentError, match="non valida"):
        store.upload_chunk("s", upload, 4, b" di causa")
    assert store.upload_chunk("s", upload, 4, b" 1") == 6
    assert "Atto 1" in store.source("s", store.finish_upload("s", upload)["name"])["text"]


def test_a_spool_left_by_an_app_that_never_came_back_goes_after_a_day(tmp_path):
    store = Store(str(tmp_path))
    old = store.begin_upload("s", "vecchio.pdf", "", 10)["id"]
    new = store.begin_upload("s", "nuovo.pdf", "", 10)["id"]
    stale = time.time() - fascicolo.SPOOL_TTL_S - 60
    os.utime(store._spool("s") / f"{old}.part", (stale, stale))
    store.purge()
    assert sorted(p.name for p in store._spool("s").iterdir()) == [f"{new}.json", f"{new}.part"]


def test_ten_thousand_pages_and_more_are_read(monkeypatch):
    # A court file of 10,000 pages was read up to 5000 until 20-11 (12,000 pages measured whole: 37 s, 255 MB peak).
    assert fascicolo.MAX_PAGES >= 50_000
    monkeypatch.setattr(fascicolo, "MAX_PAGES", 1)
    cut = fascicolo.extract("ricorso.pdf", "application/pdf", sample_pdf())
    assert cut.notes == ["lette le prime 1 pagine su 2"] and not cut.coverage()["complete"]


def _scanned_pdf(pages: int, step: int = 0) -> bytes:
    """`pages` blank pages, each `step` points wider than the one before, so an engine can tell which it was given."""
    import io

    import pypdfium2 as pdfium
    document = pdfium.PdfDocument.new()
    for n in range(pages):
        document.new_page(595 + step * n, 842)
    out = io.BytesIO()
    document.save(out)
    document.close()
    return out.getvalue()


def test_scanned_pages_a_deadline_left_are_read_in_the_background_one_batch_at_a_time(tmp_path, monkeypatch):
    read = []

    def page(image):
        read.append(image)
        return ocr.OcrResult(f"Verbale di udienza, foglio {len(read)}.", "read", 90, 5)

    monkeypatch.setattr(fascicolo, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "read_page", page)
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", -1)
    monkeypatch.setattr(fascicolo, "OCR_BATCH_PAGES", 2)
    store = Store(str(tmp_path))
    card = store.add("s", "verbale.pdf", "application/pdf", _scanned_pdf(3))
    assert not read and not card["coverage"]["complete"]
    assert any(n.startswith(fascicolo.OCR_PENDING) for n in card["notes"])
    assert store.pending_ocr("s") == [card["sourceId"]]
    assert not store.continue_ocr("s", card["sourceId"])  # out of time again: the background stops, not loops
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", 900)
    runs = CaseRuns(store)

    async def background():
        await runs.continue_ocr("s")
        await asyncio.gather(*runs._ocr.values())
        runs.ingestion.close()

    asyncio.run(background())
    assert len(read) == 3 and store.pending_ocr("s") == [] and not runs._ocr
    after = store.cards("s")[0]
    assert after["coverage"]["complete"] and not any(n.startswith(fascicolo.OCR_PENDING) for n in after["notes"])
    assert "foglio 3" in store.source("s", "verbale.pdf", 3)["text"]


def test_the_ocr_notes_count_the_whole_reading_the_backgrounds_included(tmp_path, monkeypatch):
    # rfc/069: a court file of 10,000 pages ended with 495 pages read by OCR and 34 blank, and its card still said
    # "120 pagine lette con OCR" and "10 pagine senza testo": the counts of the attachment's first minutes.
    answers = [("Verbale di udienza.", "read"), ("", "empty"), ("", "failed"), ("Firma e timbro.", "read")]

    def page(image):  # the page's width says which it is: they are read two at a time, in no fixed order
        width = int.from_bytes(image[16:20], "big") * 72 / fascicolo.OCR_DPI
        text, status = answers[round((width - 595) / 20)]
        return ocr.OcrResult(text, status, None, len(text.split()), "engine_error" if status == "failed" else "")

    monkeypatch.setattr(fascicolo, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "read_page", page)
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", -1)
    monkeypatch.setattr(fascicolo, "OCR_BATCH_PAGES", 2)
    store = Store(str(tmp_path))
    card = store.add("s", "verbale.pdf", "application/pdf", _scanned_pdf(4, step=20))
    pending = fascicolo.formats.LOCALE.say
    assert card["notes"] == [pending("ocr_pending", pages=4)]
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", 900)
    read = "{} pagine lette con OCR (cifre e nomi da verificare)"
    assert store.continue_ocr("s", card["sourceId"])
    assert store.cards("s")[0]["notes"] == [read.format(1), pending("ocr_pending", pages=2),
                                            "1 pagine senza testo leggibile"]
    assert not store.continue_ocr("s", card["sourceId"])
    after = store.cards("s")[0]
    assert after["notes"] == [read.format(2), "1 pagine scansionate non lette (OCR non riuscito)",
                              "1 pagine senza testo leggibile"]
    assert fascicolo.ocr_documents([after]) == {after["index"]}  # read wholly in the background: the model is told
    assert "nota: 2 pagine lette con OCR" in after["line"]
    answers[2] = ("Ricevuta di notifica.", "read")
    assert store.reprocess_tool("s", "verbale.pdf", "3")["ok"]
    assert store.cards("s")[0]["notes"] == [read.format(3), "1 pagine senza testo leggibile"]


def _fax(pages: int) -> bytes:
    """A fax of `pages` pages as one Group 4 TIFF, as a fax archive keeps it."""
    import io

    from PIL import Image

    frames = [Image.new("1", (400 + n, 300), 1) for n in range(pages)]
    out = io.BytesIO()
    frames[0].save(out, "TIFF", save_all=True, append_images=frames[1:], compression="group4")
    return out.getvalue()


def test_every_page_of_a_fax_tiff_is_read_in_the_background_and_can_be_examined_again(tmp_path, monkeypatch):
    # Until 07-12 a TIFF of several pages was read as its first page, and the others were gone without a note.
    import io

    from PIL import Image

    read = []

    def page(image):
        # The pages are read OCR_PARALLEL at a time: the sheet is told by its width (`_fax`), never by the order the
        # readings arrive in, which made page 3 read "foglio 2" on 08-12.
        read.append(image)
        sheet = Image.open(io.BytesIO(image)).width - 399
        return ocr.OcrResult(f"Fax del creditore, foglio {sheet}, lettura {len(read)}.", "read", 90, 5)

    monkeypatch.setattr(fascicolo, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "read_page", page)
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", -1)
    store = Store(str(tmp_path))
    card = store.add("s", "fax.tiff", "image/tiff", _fax(3))
    assert not read and not card["coverage"]["complete"] and store.pending_ocr("s") == [card["sourceId"]]
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", 900)
    assert not store.continue_ocr("s", card["sourceId"]) and store.pending_ocr("s") == []
    after = store.cards("s")[0]
    assert len(read) == 3 and after["coverage"]["complete"] and len(after["coverage"]["pages"]) == 3
    assert all(f"foglio {n}," in store.source("s", "fax.tiff", n)["text"] for n in (1, 2, 3))

    said = store.reprocess_tool("s", "fax.tiff", "2")
    assert said["ok"] and said["summary"].startswith("Riesaminate 1/1 pagine") and len(read) == 4
    assert "foglio 2, lettura 4" in store.source("s", "fax.tiff", 2)["text"]


def _ocr_answers(monkeypatch, text: str, reason: str = "") -> None:
    """Every page the OCR worker reads from now on gives `text`; with a reason of `ocr.WORDS_MISSING`, with words
    missing."""
    monkeypatch.setattr(fascicolo, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "read_page", lambda image: ocr.OcrResult(text, "read", None, len(text.split()), reason))


@pytest.mark.parametrize("reason", sorted(ocr.WORDS_MISSING))
def test_a_page_the_background_reads_with_words_missing_keeps_its_text_and_is_not_read_again(tmp_path, monkeypatch,
                                                                                            reason):
    # Until 04-12 the background indexed only a page read whole: one with a region unanswered was marked read in part,
    # so never tried again, and kept no text at all. A region the model server cut short is the same (rfc/068).
    _ocr_answers(monkeypatch, "Verbale di udienza, foglio letto in parte.", reason)
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", -1)
    store = Store(str(tmp_path))
    card = store.add("s", "verbale.pdf", "application/pdf", _scanned_pdf(1))
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", 900)
    assert not store.continue_ocr("s", card["sourceId"]) and store.pending_ocr("s") == []
    after = store.cards("s")[0]
    assert [(p["status"], p["reason"]) for p in after["coverage"]["pages"]] == [("uncertain", reason)]
    assert not after["coverage"]["complete"] and "letto in parte" in store.source("s", "verbale.pdf", 1)["text"]


def test_a_page_examined_again_takes_a_reading_as_whole_as_its_own_and_never_a_lesser_one(tmp_path, monkeypatch):
    _ocr_answers(monkeypatch, "Verbale di udienza, foglio letto in parte.", ocr.UNREAD_REGIONS)
    store = Store(str(tmp_path))
    store.add("s", "verbale.pdf", "application/pdf", _scanned_pdf(1))

    def examine_again(text, reason=""):
        _ocr_answers(monkeypatch, text, reason)
        said = store.reprocess_tool("s", "verbale.pdf", "1")
        held = store.cards("s")[0]["coverage"]["pages"][0]["status"]
        return said["ok"], said["summary"].split(".")[0], held, store.source("s", "verbale.pdf", 1)["text"]

    ok, said, held, text = examine_again("Verbale di udienza, foglio riletto in parte.", ocr.UNREAD_REGIONS)
    assert (ok, said, held) == (True, "Riesaminate 1/1 pagine", "uncertain") and "riletto in parte" in text
    ok, said, held, text = examine_again("Verbale di udienza, foglio intero.")
    assert (ok, held) == (True, "read") and "foglio intero" in text
    ok, said, held, text = examine_again("Verbale di udienza, foglio di nuovo in parte.", ocr.UNREAD_REGIONS)
    assert (ok, said, held) == (True, "Riesaminate 1/1 pagine", "read") and "foglio intero" in text


def test_many_files_at_once_wait_their_turn_instead_of_being_refused():
    queue = IngestionQueue(1, 1, waiting=2)
    started = []

    def read(name):
        started.append(name)
        time.sleep(0.05)
        return name

    async def lawyer():
        busy = await asyncio.gather(*(queue.run(read, n) for n in range(4)), return_exceptions=True)
        queue.close()
        return busy

    done = asyncio.run(lawyer())
    assert done[:3] == [0, 1, 2] and isinstance(done[3], IngestionBusy) and sorted(started) == [0, 1, 2]


def test_the_body_budget_waits_for_room_and_then_answers_busy():
    async def scene():
        budget = api.BodyBudget(100)
        first = await budget.take(80)
        waiting = asyncio.create_task(budget.take(50, wait_s=5))
        await asyncio.sleep(0.2)
        assert not waiting.done()
        budget.give(first)
        second = await waiting
        assert second == 50 and budget.taken == 50
        assert await budget.take(60, wait_s=0.2) is None
        assert await budget.take(10**9, wait_s=0.2) is None  # a body past the whole budget still waits its turn
        budget.give(second)
        assert await budget.take(10**9) == 100

    asyncio.run(scene())


def test_a_large_body_past_the_budget_is_answered_busy_and_the_budget_comes_back(http, monkeypatch):
    monkeypatch.setattr(api, "BODY_WAIT_S", 0.2)
    budget = api.app.state.bodies
    budget.taken = budget.total
    body = {"name": "atto.txt", "mimeType": "text/plain", "data": base64.b64encode(b"Atto di causa. " * 8000).decode()}
    busy = http.call("POST", "/attachments", json=body)
    assert busy.status_code == 503 and busy.headers["retry-after"] == "5"
    assert http.store.cards("Rossi/s1") == []
    budget.taken = 0
    assert http.call("POST", "/attachments", json=body).status_code == 200
    assert budget.taken == 0 and len(http.store.cards("Rossi/s1")) == 1


def test_a_body_that_declares_no_length_takes_the_budget_as_it_arrives(http, monkeypatch):
    monkeypatch.setattr(api, "BODY_WAIT_S", 0.2)
    data = base64.b64encode(b"Atto di causa. " * 8000)
    body = b'{"name": "atto.txt", "mimeType": "text/plain", "data": "' + data + b'"}'

    def undeclared():
        yield from (body[i:i + 30_000] for i in range(0, len(body), 30_000))

    json = {"Content-Type": "application/json"}
    api.app.state.bodies = api.BodyBudget(100_000)
    busy = http.call("POST", "/attachments", content=undeclared(), headers=json)
    assert busy.status_code == 503 and api.app.state.bodies.taken == 0
    api.app.state.bodies = api.BodyBudget(api.BODY_BUDGET_BYTES)
    assert http.call("POST", "/attachments", content=undeclared(), headers=json).status_code == 200
    assert api.app.state.bodies.taken == 0
