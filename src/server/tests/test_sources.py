"""Source links must open the actual evidence of this holder and conversation, including old case files."""
import sqlite3
from types import SimpleNamespace

import pypdfium2 as pdfium
from fastapi.testclient import TestClient
from test_config import deploy_env

from paperagent_server import access
from paperagent_server import app as api
from paperagent_server.access import AccessKeys
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.config import Settings


def sample_pdf():
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>"]
    for index in range(2):
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 7 0 R >> >> /Contents {4 + index * 2} 0 R >>".encode())
        text = f"Pagina {index + 1}: il pagamento della fattura 17 e documentato nella quietanza del cliente Rossi."
        stream = f"BT /F1 12 Tf 40 750 Td ({text}) Tj ET".encode()
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    pdf, offsets = b"%PDF-1.4\n", [0]
    for number, value in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode() + value + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    return pdf + f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()


def one_page_text(pdf: bytes) -> str:
    document = pdfium.PdfDocument(pdf)
    try:
        assert len(document) == 1
        return document[0].get_textpage().get_text_range()
    finally:
        document.close()


def test_original_and_page_are_the_same_document_and_removed_together(tmp_path):
    store = Store(str(tmp_path))
    data = sample_pdf()
    store.add("s", "quietanza.pdf", "application/pdf", data)
    store.add("s", "copia.pdf", "application/pdf", data)
    source = store.source("s", "copia.pdf", 2)
    assert source["name"] == "quietanza.pdf" and source["page"] == 2 and source["pages"] == 2
    identity = "sha256:" + source["sourceId"]
    assert store.source("s", identity, 2) == source
    assert store.source("other-session", identity, 2) is None
    assert "Pagina 2" in source["text"] and source["hasOriginal"]
    assert store.original_pdf("s", "quietanza.pdf").read_bytes() == data
    assert "Pagina 2" in one_page_text(store.original_pdf("s", "copia.pdf", 2))
    assert store.original_pdf("s", "quietanza.pdf", 3) is None
    assert store.source("s", "quietanza", 1) is None
    assert store.source("s", "quietanza.pdf", 3) is None
    assert store.source("s", "../quietanza.pdf", 1) is None
    store.delete("s", "quietanza.pdf")
    assert store.source("s", "copia.pdf") is None
    assert store.source("s", identity) is None
    with sqlite3.connect(store._dir("s") / "fascicolo.sqlite") as db:
        assert db.execute("SELECT count(*) FROM originals").fetchone()[0] == 0
    assert not list(store._files("s").iterdir())


def test_a_case_file_kept_before_the_files_still_opens_its_originals(tmp_path):
    # rfc/051: the originals moved from the database to files; a case file written before keeps them in its rows.
    store = Store(str(tmp_path))
    data = sample_pdf()
    doc = store.add("s", "quietanza.pdf", "application/pdf", data)
    (store._files("s") / doc["sourceId"]).unlink()
    for legacy in ("UPDATE uploads SET data = ?", "INSERT INTO originals SELECT id, ? FROM docs"):
        with sqlite3.connect(store._dir("s") / "fascicolo.sqlite") as db:
            db.execute("UPDATE uploads SET data = NULL")
            db.execute("DELETE FROM originals")
            db.execute(legacy, (data,))
        assert store.source("s", "quietanza.pdf", 2)["hasOriginal"]
        assert store.original_pdf("s", "quietanza.pdf") == data
        assert "Pagina 2" in one_page_text(store.original_pdf("s", "quietanza.pdf", 2))


def test_old_storage_migrates_without_inventing_an_original_and_can_backfill_identical_bytes(tmp_path):
    store = Store(str(tmp_path))
    data = sample_pdf()
    doc = store.add("s", "quietanza.pdf", "application/pdf", data)
    (store._files("s") / doc["sourceId"]).unlink()
    with sqlite3.connect(store._dir("s") / "fascicolo.sqlite") as db:
        db.execute("DROP TABLE originals")
    page = store.source("s", "quietanza.pdf", 2)
    assert "Pagina 2" in page["text"] and not page["hasOriginal"]
    assert store.original_pdf("s", "quietanza.pdf") is None
    store.add("s", "quietanza.pdf", "application/pdf", data)
    assert store.original_pdf("s", "quietanza.pdf").read_bytes() == data


def test_aliases_cannot_be_silently_reassigned_to_different_documents(tmp_path):
    store = Store(str(tmp_path))
    store.add("s", "a.txt", "text/plain", b"Il pagamento e avvenuto.")
    store.add("s", "b.txt", "text/plain", b"Il pagamento e avvenuto.")
    with sqlite3.connect(store._dir("s") / "fascicolo.sqlite") as db:
        assert db.execute("SELECT count(*) FROM originals").fetchone()[0] == 0
    added = store.add("s", "b.txt", "text/plain", b"Il pagamento non e avvenuto.")
    assert added["name"] == "b (2).txt"
    assert store.source("s", "b.txt")["text"] == "Il pagamento e avvenuto."
    with sqlite3.connect(store._dir("s") / "fascicolo.sqlite") as db:
        db.execute("UPDATE docs SET name = 'b.txt' WHERE name = 'b (2).txt'")
    assert store.source("s", "b.txt") is None


def test_source_http_auth_scope_original_bytes_and_private_cache(tmp_path, monkeypatch):
    key_path = tmp_path / "keys.tsv"
    access.write(key_path, [(access.digest("rossi"), "Rossi", "2026-11-02"),
                            (access.digest("bianchi"), "Bianchi", "2026-11-02")])
    store = Store(str(tmp_path / "cases"))
    pdf = sample_pdf()
    store.add("Rossi/s1", "quietanza.pdf", "application/pdf", pdf)
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(deploy_env()), raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys(str(key_path)), raising=False)
    monkeypatch.setattr(api.app.state, "runs", SimpleNamespace(_case_files=lambda: store), raising=False)
    client = TestClient(api.app)

    def get(key, suffix="", **params):
        return client.get("/v1/sessions/s1/source" + suffix,
                          params={"name": "quietanza.pdf", **params}, headers={"Authorization": f"Bearer {key}"})

    assert get("").status_code == 401
    assert get("bianchi").status_code == 404
    assert get("t" * 40).status_code == 404
    response = get("rossi", page=2)
    assert response.status_code == 200 and "Pagina 2" in response.json()["text"]
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    original = get("rossi", "/file")
    assert original.content == pdf and original.headers["content-type"] == "application/pdf"
    assert original.headers["cache-control"] == "private, no-store"
    page = get("rossi", "/file", page=2)
    assert page.headers["content-type"] == "application/pdf" and "Pagina 2" in one_page_text(page.content)
    assert get("rossi", "/file", page=3).status_code == 404
    assert get("rossi", "/file", page=0).status_code == 422
    assert get("bianchi", "/file").status_code == 404
    assert get("rossi", page=0).status_code == 422
    assert get("rossi", page=3).status_code == 404
    store.delete("Rossi/s1", "quietanza.pdf")
    assert get("rossi").status_code == 404
